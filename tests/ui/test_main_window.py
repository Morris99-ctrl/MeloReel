from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_main_window_displays_brand_and_navigation(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    assert window.windowTitle() == "MeloReel"
    assert set(window.navigation_buttons) == {"Home", "Music", "Cinema", "Analytics", "Settings"}
    assert window.navigation_buttons["Home"].isChecked()
    assert window.player_bar.objectName() == "playbackBar"
    assert window.property("activeWorkspace") == "home"


@pytest.mark.ui
def test_navigation_switches_visible_page(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    music_button: QPushButton = window.navigation_buttons["Music"]
    qtbot.mouseClick(music_button, Qt.MouseButton.LeftButton)

    assert window.page_stack.currentIndex() == 1
    assert music_button.isChecked()
    assert not window.navigation_buttons["Home"].isChecked()
    assert window.property("activeWorkspace") == "music"


@pytest.mark.ui
def test_analytics_navigation_opens_real_monthly_dashboard(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    analytics_button: QPushButton = window.navigation_buttons["Analytics"]
    qtbot.mouseClick(analytics_button, Qt.MouseButton.LeftButton)

    assert window.analytics_page is not None
    assert window.page_stack.currentWidget() is window.analytics_page
    assert window.analytics_page.objectName() != ""
    assert window.analytics_page.top_tracks_table.objectName() == "topTracksTable"
    assert window.analytics_page.metric_values["listening"].text() == "0m"
