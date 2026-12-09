from pathlib import Path

import pytest

from meloreel.core.preferences import (
    AppPreferences,
    AppPreferencesService,
    DEFAULT_START_PAGE,
    DEFAULT_VOLUME_PERCENT,
)
from meloreel.database.connection import Database
from meloreel.database.models.app_setting import AppSetting


def make_service(path: Path) -> tuple[Database, AppPreferencesService]:
    database = Database.from_path(path)
    database.initialize()
    return database, AppPreferencesService(database)


def test_load_returns_defaults_for_new_database(tmp_path: Path) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        assert service.load() == AppPreferences()
    finally:
        database.close()


def test_studio_is_a_supported_startup_page(tmp_path: Path) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    expected = AppPreferences(start_page="Studio", default_volume_percent=64)
    try:
        assert service.save(expected) == expected
        assert service.load() == expected
    finally:
        database.close()


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    expected = AppPreferences(start_page="Music", default_volume_percent=42)
    try:
        assert service.save(expected) == expected
        assert service.load() == expected
    finally:
        database.close()


def test_invalid_persisted_values_fall_back_to_defaults(tmp_path: Path) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        with database.session() as session:
            session.add_all(
                [
                    AppSetting(key="application.start_page", value="Not A Page"),
                    AppSetting(key="playback.default_volume_percent", value="loud"),
                ]
            )
        assert service.load() == AppPreferences()
    finally:
        database.close()


@pytest.mark.parametrize("page", ["", "Settings", "Unknown", None])
def test_save_rejects_unsupported_start_page(tmp_path: Path, page: str | None) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        with pytest.raises(ValueError, match="start_page"):
            service.save(AppPreferences(start_page=page, default_volume_percent=70))
    finally:
        database.close()


@pytest.mark.parametrize("volume", [-1, 101, True, 50.5, "50"])
def test_save_rejects_invalid_volume(tmp_path: Path, volume: object) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        with pytest.raises(ValueError, match="default_volume_percent"):
            service.save(AppPreferences(default_volume_percent=volume))
    finally:
        database.close()


def test_reset_to_defaults_removes_only_supported_preference_keys(tmp_path: Path) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        service.save(AppPreferences(start_page="Cinema", default_volume_percent=15))
        with database.session() as session:
            session.add(AppSetting(key="custom.user.setting", value="keep me"))

        assert service.reset_to_defaults() == AppPreferences()
        assert service.load() == AppPreferences(
            start_page=DEFAULT_START_PAGE,
            default_volume_percent=DEFAULT_VOLUME_PERCENT,
        )
        with database.session() as session:
            custom = session.get(AppSetting, "custom.user.setting")
            assert custom is not None
            assert custom.value == "keep me"
    finally:
        database.close()

def test_backup_preferences_round_trip_and_invalid_values_use_defaults(
    tmp_path: Path,
) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        expected = AppPreferences(
            automatic_backups_enabled=False,
            backup_retention_count=6,
        )
        assert service.save(expected) == expected
        assert service.load() == expected

        with database.session() as session:
            session.get(AppSetting, "backup.automatic_enabled").value = "sometimes"
            session.get(AppSetting, "backup.automatic_retention_count").value = "0"

        restored = service.load()
        assert restored.automatic_backups_enabled is True
        assert restored.backup_retention_count == 10
    finally:
        database.close()


@pytest.mark.parametrize("retention", [0, 101, True, 5.5, "5"])
def test_save_rejects_invalid_backup_retention(
    tmp_path: Path, retention: object
) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        with pytest.raises(ValueError, match="backup_retention_count"):
            service.save(AppPreferences(backup_retention_count=retention))
    finally:
        database.close()
