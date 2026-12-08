from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.core.preferences import AppPreferences, AppPreferencesService
from meloreel.database.connection import Database
from meloreel.ui.settings.page import SettingsPage


@pytest.mark.ui
def test_settings_page_exposes_database_and_preference_controls(
    qtbot, tmp_path: Path
) -> None:
    database_path = tmp_path / "meloreel.db"
    database = Database.from_path(database_path)
    database.initialize()
    page = SettingsPage(AppPreferencesService(database), database_path)
    qtbot.addWidget(page)
    page.show()

    assert page.objectName() == "settingsPage"
    assert page.start_page_combo.currentData() == "Home"
    assert page.volume_slider.value() == 70
    assert page.volume_value_label.text() == "70%"
    assert str(database_path.resolve()) == page.database_path_label.text()
    assert page.database_size_label.text() != "Not available"
    database.close()


@pytest.mark.ui
def test_settings_page_saves_user_preferences(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    service = AppPreferencesService(database)
    page = SettingsPage(service, tmp_path / "meloreel.db")
    qtbot.addWidget(page)
    page.show()

    page.start_page_combo.setCurrentIndex(page.start_page_combo.findData("Analytics"))
    page.volume_slider.setValue(33)
    qtbot.mouseClick(page.save_button, Qt.MouseButton.LeftButton)

    assert service.load() == AppPreferences(
        start_page="Analytics",
        default_volume_percent=33,
    )
    assert "Preferences saved" in page.status_label.text()
    database.close()


@pytest.mark.ui
def test_settings_page_restores_defaults(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    service = AppPreferencesService(database)
    service.save(AppPreferences(start_page="Cinema", default_volume_percent=12))
    page = SettingsPage(service, tmp_path / "meloreel.db")
    qtbot.addWidget(page)
    page.show()

    qtbot.mouseClick(page.reset_button, Qt.MouseButton.LeftButton)

    assert service.load() == AppPreferences()
    assert page.start_page_combo.currentData() == "Home"
    assert page.volume_slider.value() == 70
    assert "restored" in page.status_label.text().casefold()
    database.close()

@pytest.mark.ui
def test_settings_page_creates_verifies_and_requests_restore_of_a_backup(
    qtbot, tmp_path: Path
) -> None:
    database_path = tmp_path / "meloreel.db"
    database = Database.from_path(database_path)
    database.initialize()
    page = SettingsPage(AppPreferencesService(database), database_path)
    qtbot.addWidget(page)
    page.show()

    assert page.automatic_backups_checkbox.isChecked()
    assert page.backup_retention_spin.value() == 10
    assert page.backup_list.count() == 0

    qtbot.mouseClick(page.create_backup_button, Qt.MouseButton.LeftButton)

    assert page.backup_list.count() == 1
    assert "created and verified" in page.status_label.text().casefold()
    page.backup_list.setCurrentRow(0)
    assert page.verify_backup_button.isEnabled()
    assert page.restore_backup_button.isEnabled()

    requested: list[str] = []
    page.restore_backup_requested.connect(requested.append)
    qtbot.mouseClick(page.verify_backup_button, Qt.MouseButton.LeftButton)
    assert page.status_label.text().startswith("Verified:")

    backup_path = page.backup_list.currentItem().data(Qt.ItemDataRole.UserRole)
    qtbot.mouseClick(page.restore_backup_button, Qt.MouseButton.LeftButton)
    assert requested == [backup_path]
    database.close()


@pytest.mark.ui
def test_settings_page_saves_automatic_backup_and_retention_preferences(
    qtbot, tmp_path: Path
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    service = AppPreferencesService(database)
    page = SettingsPage(service, tmp_path / "meloreel.db")
    qtbot.addWidget(page)
    page.show()

    page.automatic_backups_checkbox.setChecked(False)
    page.backup_retention_spin.setValue(4)
    qtbot.mouseClick(page.save_button, Qt.MouseButton.LeftButton)

    saved = service.load()
    assert saved.automatic_backups_enabled is False
    assert saved.backup_retention_count == 4
    database.close()
