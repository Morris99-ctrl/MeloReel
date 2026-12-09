from pathlib import Path

import pytest

from meloreel.core.preferences import AppPreferences, AppPreferencesService
from meloreel.database.connection import Database
from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_main_window_restores_startup_workspace_and_default_volume(
    qtbot, tmp_path: Path
) -> None:
    database_path = tmp_path / "meloreel.db"
    database = Database.from_path(database_path)
    database.initialize()
    AppPreferencesService(database).save(
        AppPreferences(start_page="Analytics", default_volume_percent=28)
    )
    database.close()

    window = MainWindow(database_path)
    qtbot.addWidget(window)

    assert window._active_workspace == "Analytics"
    assert window.playback_controller.volume_percent == 28


@pytest.mark.ui
def test_main_window_can_restore_studio_as_startup_workspace(
    qtbot, tmp_path: Path
) -> None:
    database_path = tmp_path / "meloreel.db"
    database = Database.from_path(database_path)
    database.initialize()
    AppPreferencesService(database).save(AppPreferences(start_page="Studio"))
    database.close()

    window = MainWindow(database_path)
    qtbot.addWidget(window)

    assert window._active_workspace == "Studio"


@pytest.mark.ui
def test_saving_preferences_updates_volume_and_persists_values(
    qtbot, tmp_path: Path
) -> None:
    database_path = tmp_path / "meloreel.db"
    window = MainWindow(database_path)
    qtbot.addWidget(window)

    window.vault_view.bridge.savePreferences("Music", 46, True, 5)

    assert window.playback_controller.volume_percent == 46
    assert window.preferences.default_volume_percent == 46
    assert window.preferences.start_page == "Music"
    assert window.preferences.backup_retention_count == 5


@pytest.mark.ui
def test_main_window_creates_automatic_backup_when_due(
    qtbot, tmp_path: Path
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)

    window._run_scheduled_backup()
    automatic = [
        item for item in window.backup_service.list_backups()
        if item.kind == "automatic"
    ]
    assert len(automatic) == 1
    assert window.backup_service.verify_backup(automatic[0].path).is_valid

    window._run_scheduled_backup()
    assert len([
        item for item in window.backup_service.list_backups()
        if item.kind == "automatic"
    ]) == 1
