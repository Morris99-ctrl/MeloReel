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
