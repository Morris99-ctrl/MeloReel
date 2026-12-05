from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.database.connection import Database
from meloreel.ui.home.page import HomeDashboardPage


@pytest.mark.ui
def test_home_dashboard_shows_empty_states_for_new_library(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()

    assert page.objectName() == "homeDashboardPage"
    assert page.metric_values["tracks"].text() == "0"
    assert page.metric_values["movies"].text() == "0"
    assert not page.recent_tracks_table.isVisible()
    assert page.recent_tracks_empty.isVisible()
    assert page.recent_movies_empty.isVisible()
    assert page.recent_listening_empty.isVisible()
    database.close()


@pytest.mark.ui
def test_home_dashboard_quick_actions_emit_navigation_requests(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    requested: list[str] = []
    page.navigate_requested.connect(requested.append)

    qtbot.mouseClick(page.open_music_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(page.open_cinema_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(page.open_analytics_button, Qt.MouseButton.LeftButton)

    assert requested == ["Music", "Cinema", "Analytics"]
    database.close()
