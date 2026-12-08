"""SQLite engine, safe legacy adoption and Alembic migration management."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import Engine, create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker

from meloreel.database.models import Base


class Database:
    """Owns the SQLAlchemy engine, migration lifecycle and session factory."""

    def __init__(self, database_url: str, *, echo: bool = False) -> None:
        self.engine: Engine = create_engine(
            database_url,
            echo=echo,
            future=True,
            connect_args={"check_same_thread": False}
            if database_url.startswith("sqlite")
            else {},
        )
        self._sqlite_path = (
            Path(self.engine.url.database).expanduser().resolve()
            if self.engine.dialect.name == "sqlite"
            and self.engine.url.database not in (None, "", ":memory:")
            else None
        )

        if self.engine.dialect.name == "sqlite":
            self._configure_sqlite(self.engine)

        self._session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    @classmethod
    def from_path(cls, database_path: Path, *, echo: bool = False) -> "Database":
        """Create a database manager for a SQLite file path."""
        database_path = database_path.expanduser().resolve()
        database_path.parent.mkdir(parents=True, exist_ok=True)
        return cls(f"sqlite:///{database_path.as_posix()}", echo=echo)

    @property
    def sqlite_path(self) -> Path | None:
        """Return the resolved SQLite file path, or None for in-memory databases."""

        return self._sqlite_path

    @staticmethod
    def _configure_sqlite(engine: Engine) -> None:
        """Enable SQLite foreign-key enforcement and WAL journaling."""

        @event.listens_for(engine, "connect")
        def set_sqlite_pragmas(dbapi_connection: object, _connection_record: object) -> None:
            cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()

    def initialize(self) -> None:
        """Upgrade a new database or safely adopt a pre-Alembic database.

        Existing v0.6 installations are backed up before the compatibility
        bootstrap. Their current tables are then checked against the ORM models
        before the baseline revision is stamped. A partially compatible database
        is left in place with its backup and an actionable error; it is never
        silently stamped as current.
        """

        inspector = inspect(self.engine)
        table_names = set(inspector.get_table_names())
        application_tables = table_names - {"alembic_version"}

        if "alembic_version" in table_names:
            current_revision = self._current_revision()
            if current_revision is None and application_tables:
                self._adopt_legacy_database()
            else:
                self._run_migrations()
            return

        if application_tables:
            self._adopt_legacy_database()
            return

        self._run_migrations()

    def _adopt_legacy_database(self) -> None:
        """Back up and baseline a database created before Alembic was enabled."""
        backup_path = self._create_pre_migration_backup()
        if backup_path is not None:
            import logging

            logging.getLogger("meloreel.database").info(
                "Created pre-migration database backup: %s", backup_path
            )

        # Preserve the old startup compatibility behaviour for existing user
        # databases: add newly introduced tables, then repair the known legacy
        # genre columns before validating and recording the baseline revision.
        Base.metadata.create_all(self.engine)
        self._upgrade_local_schema()
        self._ensure_legacy_indexes()
        self._validate_legacy_schema()
        self._stamp_baseline()

    def _alembic_config(self) -> Config:
        """Build an Alembic config that uses this application's migration files."""
        config = Config()
        migration_directory = Path(__file__).resolve().parent / "migrations"
        config.set_main_option("script_location", str(migration_directory))
        config.set_main_option(
            "sqlalchemy.url",
            self.engine.url.render_as_string(hide_password=False).replace("%", "%%"),
        )
        return config

    def _run_migrations(self) -> None:
        config = self._alembic_config()
        with self.engine.connect() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")

    def _stamp_baseline(self) -> None:
        config = self._alembic_config()
        with self.engine.connect() as connection:
            config.attributes["connection"] = connection
            command.stamp(config, "head")

    def _current_revision(self) -> str | None:
        with self.engine.connect() as connection:
            return MigrationContext.configure(connection).get_current_revision()

    def _create_pre_migration_backup(self) -> Path | None:
        """Create a consistent SQLite backup before changing a legacy database."""
        if self._sqlite_path is None:
            return None

        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        destination = (
            self._sqlite_path.parent
            / "backups"
            / f"meloreel-before-alembic-{timestamp}.sqlite3"
        )
        return self.backup_to(destination)

    def backup_to(self, destination: Path) -> Path:
        """Write a consistent SQLite snapshot to an atomically replaced file.

        SQLite's online backup API includes committed WAL content, unlike a
        plain copy of the main database file. The temporary snapshot is checked
        before it replaces the requested destination.
        """
        if self.engine.dialect.name != "sqlite":
            raise RuntimeError("Database backups are currently supported for SQLite only.")

        target = destination.expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        if self._sqlite_path is not None and target == self._sqlite_path:
            raise ValueError("A database backup cannot overwrite the active database.")

        temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        try:
            with self.engine.connect() as source_connection:
                raw_source = source_connection.connection.driver_connection
                target_connection = sqlite3.connect(str(temporary))
                try:
                    raw_source.backup(target_connection)
                    check = target_connection.execute("PRAGMA quick_check").fetchone()
                    if check is None or check[0] != "ok":
                        raise RuntimeError(
                            f"SQLite backup integrity check failed: {check!r}"
                        )
                finally:
                    # sqlite3.Connection's context manager commits or rolls
                    # back but does not close its file handle. Windows needs
                    # the target handle closed before the atomic rename.
                    target_connection.close()
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        return target

    def _upgrade_local_schema(self) -> None:
        """Repair the limited legacy columns created before Alembic was enabled."""
        inspector = inspect(self.engine)
        tables = set(inspector.get_table_names())
        if "tracks" not in tables:
            return

        track_columns = {
            column["name"] for column in inspector.get_columns("tracks")
        }
        track_upgrades = {
            "metadata_version": "INTEGER NOT NULL DEFAULT 0",
            "genre_classification_status": "VARCHAR(24)",
            "genre_model_id": "VARCHAR(200)",
            "genre_classified_at": "DATETIME",
            "genre_classification_error": "TEXT",
        }
        with self.engine.begin() as connection:
            for column_name, column_type in track_upgrades.items():
                if column_name not in track_columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE tracks ADD COLUMN {column_name} {column_type}"
                    )

        if "track_genres" in tables:
            genre_columns = {
                column["name"]
                for column in inspector.get_columns("track_genres")
            }
            with self.engine.begin() as connection:
                if "model_id" not in genre_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE track_genres ADD COLUMN model_id VARCHAR(200)"
                    )
                if "classified_at" not in genre_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE track_genres ADD COLUMN classified_at DATETIME"
                    )

    def _ensure_legacy_indexes(self) -> None:
        """Create missing ORM indexes when adopting an older SQLite database."""
        inspector = inspect(self.engine)
        for table in Base.metadata.sorted_tables:
            existing = {
                item.get("name")
                for item in inspector.get_indexes(table.name)
            }
            for index in table.indexes:
                if index.name not in existing:
                    index.create(bind=self.engine, checkfirst=True)

    def _validate_legacy_schema(self) -> None:
        """Refuse to stamp the baseline if an existing table is structurally behind."""
        inspector = inspect(self.engine)
        failures: list[str] = []
        existing_tables = set(inspector.get_table_names())

        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                failures.append(f"missing table {table.name}")
                continue
            actual_columns = {
                column["name"] for column in inspector.get_columns(table.name)
            }
            missing_columns = sorted(
                column.name for column in table.columns
                if column.name not in actual_columns
            )
            if missing_columns:
                failures.append(
                    f"{table.name} is missing columns: {', '.join(missing_columns)}"
                )

        if not failures:
            with self.engine.connect() as connection:
                differences = compare_metadata(
                    MigrationContext.configure(connection),
                    Base.metadata,
                )
            if differences:
                failures.append(
                    "schema metadata differs from the current ORM models: "
                    + "; ".join(str(item) for item in differences[:8])
                )

        if failures:
            details = "; ".join(failures)
            raise RuntimeError(
                "The existing MeloReel database could not be safely adopted by "
                "the Alembic baseline. No baseline was stamped. A pre-migration "
                "backup was created when the database is file-backed. "
                f"Schema differences: {details}"
            )

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Provide a transactional session that commits or rolls back safely."""
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def close(self) -> None:
        """Dispose of the connection pool."""
        self.engine.dispose()
