"""Verified, retention-managed backups for MeloReel's local SQLite database."""

from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from meloreel.database.connection import Database
_BASE_REQUIRED_TABLES = frozenset(
    {
        "app_settings",
        "library_locations",
        "artists",
        "genres",
        "albums",
        "tracks",
        "track_genres",
        "listening_sessions",
        "playlists",
        "playlist_tracks",
        "movies",
        "movie_watch_sessions",
        "alembic_version",
    }
)
_REVISION_REQUIRED_TABLES = {
    "0001_initial_schema": _BASE_REQUIRED_TABLES,
    "0002_smart_playlists": _BASE_REQUIRED_TABLES | {"smart_playlists"},
    "0003_movie_collections": (
        _BASE_REQUIRED_TABLES
        | {"smart_playlists", "movie_collections", "movie_collection_items"}
    ),
}

_BACKUP_NAME = re.compile(
    r"^meloreel-(manual|automatic|before-restore)-(\d{8}T\d{12}Z)-([0-9a-f]{6})\.sqlite3$"
)
_BACKUP_KINDS = frozenset({"manual", "automatic", "before-restore"})
_MIN_RETENTION = 1
_MAX_RETENTION = 100


class BackupError(RuntimeError):
    """A backup or restore operation could not be completed safely."""


@dataclass(frozen=True, slots=True)
class BackupInfo:
    """Metadata for one managed database backup."""

    path: Path
    kind: str
    created_at: datetime
    size_bytes: int


@dataclass(frozen=True, slots=True)
class BackupVerification:
    """Integrity and schema checks for a database backup."""

    path: Path
    is_valid: bool
    message: str
    schema_revision: str | None = None
    table_count: int = 0
    foreign_key_errors: int = 0


@dataclass(frozen=True, slots=True)
class BackupRestoreResult:
    """The restored backup and the safety snapshot made before replacement."""

    restored_backup: BackupInfo
    safety_backup: BackupInfo


class DatabaseBackupService:
    """Create, inspect, retain and safely restore local SQLite snapshots.

    Backups contain the SQLite database only. Artwork is a rebuildable local
    cache and original media files are never copied or modified.
    """

    def __init__(self, database: Database) -> None:
        if database.sqlite_path is None:
            raise RuntimeError("Managed backups require a file-backed SQLite database.")
        self.database = database
        self.database_path = database.sqlite_path
        self.backup_directory = self.database_path.parent / "backups"

    def create_backup(self, kind: str = "manual") -> BackupInfo:
        """Create a consistent online snapshot and verify it before listing it."""

        if kind not in _BACKUP_KINDS:
            raise ValueError(f"Backup kind must be one of: {', '.join(sorted(_BACKUP_KINDS))}")
        self.backup_directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        suffix = uuid4().hex[:6]
        destination = self.backup_directory / (
            f"meloreel-{kind}-{timestamp}-{suffix}.sqlite3"
        )
        try:
            self.database.backup_to(destination)
            verification = self.verify_backup(destination)
            if not verification.is_valid:
                destination.unlink(missing_ok=True)
                raise BackupError(
                    f"The new backup did not pass verification: {verification.message}"
                )
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return self._record(destination)

    def list_backups(self) -> tuple[BackupInfo, ...]:
        """Return managed backups newest first, ignoring unrelated SQLite files."""

        if not self.backup_directory.is_dir():
            return ()
        records: list[BackupInfo] = []
        for path in self.backup_directory.iterdir():
            if not path.is_file() or path.is_symlink() or not _BACKUP_NAME.fullmatch(path.name):
                continue
            try:
                records.append(self._record(path))
            except (OSError, ValueError):
                # Ignore damaged or manually renamed files instead of failing Settings.
                continue
        return tuple(sorted(records, key=lambda item: item.created_at, reverse=True))

    def verify_backup(self, backup_path: Path) -> BackupVerification:
        """Check SQLite integrity, foreign keys and the minimum migratable schema."""

        try:
            path = self._managed_backup_path(backup_path)
            connection = sqlite3.connect(str(path))
            try:
                integrity_rows = connection.execute("PRAGMA quick_check").fetchall()
                if not integrity_rows or any(row[0] != "ok" for row in integrity_rows):
                    detail = "; ".join(str(row[0]) for row in integrity_rows[:5])
                    return BackupVerification(
                        path, False, f"SQLite quick_check failed: {detail or 'no result'}"
                    )

                foreign_key_rows = connection.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall()
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()
                }
                missing_base_tables = sorted(_BASE_REQUIRED_TABLES - tables)
                if missing_base_tables:
                    return BackupVerification(
                        path,
                        False,
                        "Required MeloReel tables are missing: "
                        + ", ".join(missing_base_tables),
                        table_count=len(tables),
                        foreign_key_errors=len(foreign_key_rows),
                    )
                revision_rows = connection.execute(
                    "SELECT version_num FROM alembic_version"
                ).fetchall()
                if len(revision_rows) != 1 or not revision_rows[0][0]:
                    return BackupVerification(
                        path,
                        False,
                        "The backup has no single valid Alembic schema revision.",
                        table_count=len(tables),
                        foreign_key_errors=len(foreign_key_rows),
                    )
                revision = str(revision_rows[0][0])
                revision_tables = _REVISION_REQUIRED_TABLES.get(revision)
                if revision_tables is None:
                    return BackupVerification(
                        path,
                        False,
                        f"The backup uses an unsupported Alembic schema revision: {revision}.",
                        schema_revision=revision,
                        table_count=len(tables),
                        foreign_key_errors=len(foreign_key_rows),
                    )
                missing_revision_tables = sorted(revision_tables - tables)
                if missing_revision_tables:
                    return BackupVerification(
                        path,
                        False,
                        "Tables required by schema revision "
                        f"{revision} are missing: " + ", ".join(missing_revision_tables),
                        schema_revision=revision,
                        table_count=len(tables),
                        foreign_key_errors=len(foreign_key_rows),
                    )
                if foreign_key_rows:
                    return BackupVerification(
                        path,
                        False,
                        f"SQLite found {len(foreign_key_rows)} foreign-key violation(s).",
                        schema_revision=str(revision_rows[0][0]),
                        table_count=len(tables),
                        foreign_key_errors=len(foreign_key_rows),
                    )
                return BackupVerification(
                    path=path,
                    is_valid=True,
                    message=(
                        "SQLite integrity, foreign keys and minimum MeloReel schema are valid."
                    ),
                    schema_revision=str(revision_rows[0][0]),
                    table_count=len(tables),
                )
            finally:
                connection.close()
        except (OSError, sqlite3.Error, ValueError) as exc:
            return BackupVerification(
                path=Path(backup_path).expanduser(),
                is_valid=False,
                message=f"Backup verification failed: {exc}",
            )

    def create_automatic_backup_if_due(
        self,
        *,
        enabled: bool,
        retention_count: int,
        now: datetime | None = None,
    ) -> BackupInfo | None:
        """Create at most one automatic backup per rolling 24-hour period."""

        self._validate_retention(retention_count)
        if not enabled:
            return None
        current_time = now or datetime.now(UTC)
        if current_time.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        current_time = current_time.astimezone(UTC)
        latest = next(
            (item for item in self.list_backups() if item.kind == "automatic"),
            None,
        )
        if latest is not None and current_time - latest.created_at < timedelta(hours=24):
            return None
        backup = self.create_backup("automatic")
        self.prune_automatic_backups(retention_count)
        return backup

    def prune_automatic_backups(self, retention_count: int) -> int:
        """Keep the newest configured number of automatic backups only.

        Manual and before-restore safety snapshots are never removed by retention.
        """

        self._validate_retention(retention_count)
        automatic = [item for item in self.list_backups() if item.kind == "automatic"]
        removed = 0
        for item in automatic[retention_count:]:
            item.path.unlink(missing_ok=True)
            removed += 1
        return removed

    def restore_backup(self, backup_path: Path) -> BackupRestoreResult:
        """Restore a verified managed backup, keeping a rollback snapshot.

        The candidate is copied to a staging file and checked before the active
        database is touched. The active WAL is checkpointed and the SQLAlchemy
        pool is disposed before atomic replacement. Migrations are then applied.
        If replacement or migration fails, the pre-restore snapshot is put back.
        """

        candidate = self._managed_backup_path(backup_path)
        verification = self.verify_backup(candidate)
        if not verification.is_valid:
            raise BackupError(f"Refusing to restore an invalid backup: {verification.message}")

        safety_backup = self.create_backup("before-restore")
        staging = self.database_path.with_name(
            f".{self.database_path.name}.{uuid4().hex}.restore"
        )
        replaced = False
        try:
            self._copy_sqlite_snapshot(candidate, staging)
            with self.database.engine.connect() as connection:
                checkpoint = connection.exec_driver_sql(
                    "PRAGMA wal_checkpoint(TRUNCATE)"
                ).one()
                if checkpoint and int(checkpoint[0]) != 0:
                    raise BackupError("The active database could not be checkpointed for restore.")
            self.database.engine.dispose()
            self._remove_wal_sidecars()
            os.replace(staging, self.database_path)
            replaced = True
            self.database.initialize()
        except Exception as exc:
            staging.unlink(missing_ok=True)
            if replaced:
                rollback = self.database_path.with_name(
                    f".{self.database_path.name}.{uuid4().hex}.rollback"
                )
                try:
                    self.database.engine.dispose()
                    self._copy_sqlite_snapshot(safety_backup.path, rollback)
                    self._remove_wal_sidecars()
                    os.replace(rollback, self.database_path)
                    self.database.initialize()
                except Exception as rollback_exc:
                    rollback.unlink(missing_ok=True)
                    raise BackupError(
                        "Restore failed and automatic rollback also failed. "
                        f"Keep the safety backup at {safety_backup.path}. "
                        f"Restore error: {exc}. Rollback error: {rollback_exc}"
                    ) from rollback_exc
                finally:
                    rollback.unlink(missing_ok=True)
            raise BackupError(
                "Restore did not complete. The original database was preserved or "
                f"recovered from the safety snapshot at {safety_backup.path}. Details: {exc}"
            ) from exc
        finally:
            staging.unlink(missing_ok=True)

        return BackupRestoreResult(
            restored_backup=self._record(candidate),
            safety_backup=safety_backup,
        )

    def _managed_backup_path(self, backup_path: Path) -> Path:
        """Reject paths outside the managed folder and files not created by this service."""

        candidate = Path(backup_path).expanduser()
        if candidate.is_symlink():
            raise ValueError("Symbolic-link backups are not accepted.")
        resolved = candidate.resolve(strict=True)
        match = _BACKUP_NAME.fullmatch(resolved.name)
        if (
            resolved.parent != self.backup_directory.resolve()
            or match is None
            or not resolved.is_file()
        ):
            raise ValueError("Select a backup created in MeloReel's managed backups folder.")
        try:
            datetime.strptime(match.group(2), "%Y%m%dT%H%M%S%fZ")
        except ValueError as exc:
            raise ValueError("The managed backup filename contains an invalid timestamp.") from exc
        return resolved

    @staticmethod
    def _record(path: Path) -> BackupInfo:
        match = _BACKUP_NAME.fullmatch(path.name)
        if match is None:
            raise ValueError("The file name is not a managed MeloReel backup.")
        created_at = datetime.strptime(
            match.group(2), "%Y%m%dT%H%M%S%fZ"
        ).replace(tzinfo=UTC)
        return BackupInfo(
            path=path,
            kind=match.group(1),
            created_at=created_at,
            size_bytes=path.stat().st_size,
        )

    @staticmethod
    def _validate_retention(retention_count: int) -> None:
        if (
            isinstance(retention_count, bool)
            or not isinstance(retention_count, int)
            or not _MIN_RETENTION <= retention_count <= _MAX_RETENTION
        ):
            raise ValueError(
                f"retention_count must be an integer from {_MIN_RETENTION} to {_MAX_RETENTION}"
            )

    @staticmethod
    def _copy_sqlite_snapshot(source: Path, destination: Path) -> None:
        """Copy committed SQLite content using the online backup API."""

        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.unlink(missing_ok=True)
        source_connection = sqlite3.connect(str(source))
        destination_connection = sqlite3.connect(str(destination))
        try:
            source_connection.backup(destination_connection)
            integrity_rows = destination_connection.execute("PRAGMA quick_check").fetchall()
            if not integrity_rows or any(row[0] != "ok" for row in integrity_rows):
                raise BackupError("The staged restore copy failed SQLite integrity checking.")
            foreign_key_rows = destination_connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()
            if foreign_key_rows:
                raise BackupError(
                    f"The staged restore copy has {len(foreign_key_rows)} foreign-key violation(s)."
                )
            destination_connection.commit()
        finally:
            destination_connection.close()
            source_connection.close()

    def _remove_wal_sidecars(self) -> None:
        """Remove stale WAL files after every application connection is disposed."""

        Path(f"{self.database_path}-wal").unlink(missing_ok=True)
        Path(f"{self.database_path}-shm").unlink(missing_ok=True)
