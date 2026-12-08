from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_main_window_displays_brand_and_navigation(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    assert window.windowTitle() == "MeloReel"
    assert window.navigation_panel is not None
    assert window.navigation_panel.objectName() == "htmlNavigationPanel"
    assert window.navigation_panel.active_page == "Home"
    assert window.player_bar.objectName() == "playbackBar"
    assert window.property("activeWorkspace") == "home"


@pytest.mark.ui
def test_navigation_switches_visible_page(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    window.navigation_panel.request_navigation("Music")

    assert window.page_stack.currentIndex() == 1
    assert window.navigation_panel.active_page == "Music"
    assert window.property("activeWorkspace") == "music"


@pytest.mark.ui
def test_analytics_navigation_opens_real_monthly_dashboard(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    window.navigation_panel.request_navigation("Analytics")

    assert window.navigation_panel.active_page == "Analytics"
    assert window.analytics_page is not None
    assert window.page_stack.currentWidget() is window.analytics_page
    assert window.analytics_page.objectName() != ""
    assert window.analytics_page.top_tracks_table.objectName() == "topTracksTable"
    assert window.analytics_page.metric_values["listening"].text() == "0m"



@pytest.mark.ui
def test_html_sidebar_collapses_and_restores_its_layout(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    assert window.navigation_panel is not None
    assert window.sidebar.width() == 220

    window.set_sidebar_collapsed(True)

    assert window.sidebar_collapsed is True
    assert window.sidebar.width() == 68
    assert window.navigation_panel.collapsed is True

    window.navigation_panel.request_navigation("Cinema")
    assert window.navigation_panel.active_page == "Cinema"
    assert window.property("activeWorkspace") == "cinema"

    window.set_sidebar_collapsed(False)
    assert window.sidebar.width() == 220
    assert window.navigation_panel.collapsed is False
    assert window.navigation_panel.active_page == "Cinema"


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
