from datetime import timedelta
from pathlib import Path
import sqlite3

import pytest

from meloreel.database.backups import BackupError, DatabaseBackupService
from meloreel.database.connection import Database
from meloreel.database.models.app_setting import AppSetting


def make_service(tmp_path: Path) -> tuple[Database, DatabaseBackupService]:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    return database, DatabaseBackupService(database)


def test_manual_backup_is_listed_and_passes_full_verification(tmp_path: Path) -> None:
    database, service = make_service(tmp_path)
    try:
        with database.session() as session:
            session.add(AppSetting(key="backup_probe", value="present"))

        backup = service.create_backup()

        assert backup.kind == "manual"
        assert backup.path.parent == service.backup_directory
        assert backup.size_bytes > 0
        assert service.list_backups() == (backup,)
        verification = service.verify_backup(backup.path)
        assert verification.is_valid
        assert verification.schema_revision == "0003_movie_collections"
        assert verification.foreign_key_errors == 0
        assert verification.table_count > 10
    finally:
        database.close()


def test_restore_replaces_database_and_keeps_a_verified_pre_restore_snapshot(
    tmp_path: Path,
) -> None:
    database, service = make_service(tmp_path)
    try:
        with database.session() as session:
            session.add(AppSetting(key="backup_probe", value="from backup"))
        backup = service.create_backup()

        with database.session() as session:
            setting = session.get(AppSetting, "backup_probe")
            assert setting is not None
            setting.value = "current value"

        result = service.restore_backup(backup.path)

        with database.session() as session:
            restored_setting = session.get(AppSetting, "backup_probe")
        assert restored_setting is not None
        assert restored_setting.value == "from backup"
        assert result.restored_backup.path == backup.path
        assert result.safety_backup.kind == "before-restore"
        assert result.safety_backup.path.is_file()
        safety_verification = service.verify_backup(result.safety_backup.path)
        assert safety_verification.is_valid
        with database.engine.connect() as connection:
            assert connection.exec_driver_sql("PRAGMA quick_check").scalar_one() == "ok"
    finally:
        database.close()


def test_corrupt_backup_fails_verification_and_cannot_be_restored(
    tmp_path: Path,
) -> None:
    database, service = make_service(tmp_path)
    try:
        service.backup_directory.mkdir(parents=True, exist_ok=True)
        corrupt = service.backup_directory / (
            "meloreel-manual-20261208T120000000000Z-a1b2c3.sqlite3"
        )
        corrupt.write_bytes(b"not a SQLite database")

        verification = service.verify_backup(corrupt)
        assert not verification.is_valid
        assert "failed" in verification.message.casefold()

        with pytest.raises(BackupError, match="Refusing to restore"):
            service.restore_backup(corrupt)
        assert len(service.list_backups()) == 1
    finally:
        database.close()


def test_automatic_backups_are_daily_and_retention_never_removes_manual_snapshots(
    tmp_path: Path,
) -> None:
    database, service = make_service(tmp_path)
    try:
        manual = service.create_backup("manual")
        first = service.create_automatic_backup_if_due(
            enabled=True, retention_count=2
        )
        assert first is not None
        assert service.create_automatic_backup_if_due(
            enabled=True,
            retention_count=2,
            now=first.created_at + timedelta(hours=23),
        ) is None

        second = service.create_automatic_backup_if_due(
            enabled=True,
            retention_count=2,
            now=first.created_at + timedelta(hours=25),
        )
        assert second is not None
        third = service.create_automatic_backup_if_due(
            enabled=True,
            retention_count=1,
            now=first.created_at + timedelta(hours=50),
        )
        assert third is not None

        automatic = [item for item in service.list_backups() if item.kind == "automatic"]
        assert len(automatic) == 1
        assert automatic[0].path == third.path
        assert manual.path.is_file()
        assert first.path.exists() is False
        assert second.path.exists() is False
    finally:
        database.close()


def test_automatic_backup_can_be_disabled_and_retention_is_validated(
    tmp_path: Path,
) -> None:
    database, service = make_service(tmp_path)
    try:
        assert service.create_automatic_backup_if_due(
            enabled=False, retention_count=10
        ) is None
        with pytest.raises(ValueError, match="retention_count"):
            service.prune_automatic_backups(0)
        with pytest.raises(ValueError, match="retention_count"):
            service.create_automatic_backup_if_due(
                enabled=True, retention_count=True
            )
    finally:
        database.close()


def test_backup_service_rejects_an_external_restore_path(tmp_path: Path) -> None:
    database, service = make_service(tmp_path)
    try:
        external = tmp_path / "outside.sqlite3"
        external.write_bytes(b"not a managed backup")
        with pytest.raises(ValueError, match="managed backups folder"):
            service.restore_backup(external)
    finally:
        database.close()

def test_restore_upgrades_an_older_supported_schema_revision(tmp_path: Path) -> None:
    from alembic import command

    database, service = make_service(tmp_path)
    try:
        command.downgrade(database._alembic_config(), "0001_initial_schema")
        older_backup = service.create_backup("manual")
        verification = service.verify_backup(older_backup.path)
        assert verification.is_valid
        assert verification.schema_revision == "0001_initial_schema"

        database.initialize()
        assert database._current_revision() == "0003_movie_collections"

        service.restore_backup(older_backup.path)

        assert database._current_revision() == "0003_movie_collections"
        assert service.verify_backup(older_backup.path).is_valid
    finally:
        database.close()


def test_restore_failure_recovers_the_before_restore_database(
    tmp_path: Path, monkeypatch
) -> None:
    database, service = make_service(tmp_path)
    try:
        with database.session() as session:
            session.add(AppSetting(key="restore_rollback", value="original"))
        candidate = service.create_backup("manual")
        with database.session() as session:
            setting = session.get(AppSetting, "restore_rollback")
            assert setting is not None
            setting.value = "latest"

        original_initialize = database.initialize
        calls = 0

        def fail_once() -> None:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("simulated migration failure")
            original_initialize()

        monkeypatch.setattr(database, "initialize", fail_once)
        with pytest.raises(BackupError, match="preserved or recovered"):
            service.restore_backup(candidate.path)

        assert calls == 2
        with database.session() as session:
            setting = session.get(AppSetting, "restore_rollback")
        assert setting is not None
        assert setting.value == "latest"
        safety = [
            item for item in service.list_backups()
            if item.kind == "before-restore"
        ]
        assert len(safety) == 1
        assert service.verify_backup(safety[0].path).is_valid
    finally:
        database.close()

def test_verification_checks_tables_required_by_the_declared_revision(
    tmp_path: Path,
) -> None:
    database, service = make_service(tmp_path)
    try:
        backup = service.create_backup()
        connection = sqlite3.connect(str(backup.path))
        try:
            connection.execute("DROP TABLE movie_collection_items")
            connection.commit()
        finally:
            connection.close()

        verification = service.verify_backup(backup.path)
        assert not verification.is_valid
        assert verification.schema_revision == "0003_movie_collections"
        assert "movie_collection_items" in verification.message
    finally:
        database.close()

