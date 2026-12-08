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



@pytest.mark.ui
def test_sidebar_collapses_to_icon_rail_and_restores_labels(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    assert window.sidebar.width() == 220
    assert window.navigation_buttons["Home"].text() == "Home"

    qtbot.mouseClick(window.sidebar_toggle_button, Qt.MouseButton.LeftButton)

    assert window.sidebar_collapsed is True
    assert window.sidebar.width() == 68
    assert window.navigation_buttons["Home"].text() == ""
    assert not window.navigation_buttons["Home"].icon().isNull()
    assert "Home" in window.navigation_buttons["Home"].toolTip()
    assert "Ctrl+1" in window.navigation_buttons["Home"].toolTip()

    qtbot.mouseClick(window.navigation_buttons["Cinema"], Qt.MouseButton.LeftButton)
    assert window.navigation_buttons["Cinema"].isChecked()
    assert window.property("activeWorkspace") == "cinema"

    window.set_sidebar_collapsed(False)
    assert window.sidebar.width() == 220
    assert window.navigation_buttons["Cinema"].text() == "Cinema"
    assert window.navigation_buttons["Cinema"].isChecked()


@pytest.mark.ui
def test_shell_toast_displays_message_and_uses_auto_dismiss_timer(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    window.show_toast("Library scan complete.", timeout_ms=1200)

    assert window.toast_notification.isVisible()
    assert window.toast_notification.message_label.text() == "Library scan complete."
    assert window.toast_notification._hide_timer.isActive()



@pytest.mark.ui
def test_home_resume_request_uses_existing_cinema_resume_flow(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    calls: list[tuple[int, bool]] = []
    monkeypatch.setattr(
        window,
        "_open_movie_by_id",
        lambda movie_id, *, play: calls.append((movie_id, play)),
    )

    window.home_page.resume_movie_requested.emit(42)

    assert calls == [(42, True)]
