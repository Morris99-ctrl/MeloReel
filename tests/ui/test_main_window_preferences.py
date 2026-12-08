from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.core.preferences import AppPreferences, AppPreferencesService
from meloreel.database.connection import Database
from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_main_window_restores_startup_page_and_default_volume(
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
    window.show()

    assert window.page_stack.currentWidget() is window.analytics_page
    assert window.navigation_panel.active_page == "Analytics"
    assert window.playback_controller.volume_percent == 28


@pytest.mark.ui
def test_main_window_can_restore_studio_as_startup_page(
    qtbot, tmp_path: Path
) -> None:
    database_path = tmp_path / "meloreel.db"
    database = Database.from_path(database_path)
    database.initialize()
    AppPreferencesService(database).save(AppPreferences(start_page="Studio"))
    database.close()

    window = MainWindow(database_path)
    qtbot.addWidget(window)

    assert window.page_stack.currentWidget() is window.studio_page
    assert window.navigation_panel.active_page == "Studio"
    assert window.property("activeWorkspace") == "studio"


@pytest.mark.ui
def test_saving_settings_updates_current_playback_volume(
    qtbot, tmp_path: Path
) -> None:
    database_path = tmp_path / "meloreel.db"
    window = MainWindow(database_path)
    qtbot.addWidget(window)
    window.show()
    window.navigation_panel.request_navigation("Settings")

    assert window.settings_page is not None
    window.settings_page.volume_slider.setValue(46)
    qtbot.mouseClick(window.settings_page.save_button, Qt.MouseButton.LeftButton)

    assert window.playback_controller.volume_percent == 46
    assert window.preferences.default_volume_percent == 46

@pytest.mark.ui
def test_main_window_creates_automatic_backup_when_due(
    qtbot, tmp_path: Path
) -> None:
    database_path = tmp_path / "meloreel.db"
    window = MainWindow(database_path)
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
