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
def test_closing_main_window_destroys_owned_webengine_pages(
    qtbot, tmp_path: Path,
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)

    assert window.navigation_panel is not None
    assert window.home_page is not None
    assert window.studio_page is not None
    assert window.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

    destroyed_pages: list[str] = []
    for name, view in (
        ("navigation", window.navigation_panel),
        ("home", window.home_page),
        ("studio", window.studio_page),
    ):
        view.page().destroyed.connect(
            lambda *_args, page_name=name: destroyed_pages.append(page_name)
        )

    assert window.close()
    qtbot.waitUntil(
        lambda: set(destroyed_pages) == {"navigation", "home", "studio"},
        timeout=5000,
    )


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



@pytest.mark.ui
def test_studio_workspace_is_registered_after_existing_pages(
    qtbot, tmp_path: Path
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)

    assert window.studio_page is not None
    assert window.page_stack.indexOf(window.studio_page) == 5

    window.navigation_panel.request_navigation("Studio")

    assert window.page_stack.currentWidget() is window.studio_page
    assert window.navigation_panel.active_page == "Studio"
    assert window.property("activeWorkspace") == "studio"


@pytest.mark.ui
def test_studio_audio_focus_preserves_unloaded_music_resume_checkpoint(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    controller = window.playback_controller
    controller.set_resume_position_ms(42_000)
    cinema_pauses: list[bool] = []
    monkeypatch.setattr(
        window.cinema_page,
        "pause_active_movie",
        lambda: cinema_pauses.append(True),
    )

    # A restored queue may have a saved position but no loaded QMediaPlayer
    # source. Starting Studio must not replace that checkpoint with position 0.
    window.studio_page.playback_started.emit()

    assert controller.resume_position_ms == 42_000
    assert cinema_pauses == [True]


@pytest.mark.ui
def test_music_playback_takes_audio_focus_from_studio_and_cinema(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    studio_pauses: list[bool] = []
    cinema_pauses: list[bool] = []
    monkeypatch.setattr(window.studio_page, "pause", lambda: studio_pauses.append(True))
    monkeypatch.setattr(
        window.cinema_page,
        "pause_active_movie",
        lambda: cinema_pauses.append(True),
    )

    window._on_music_playback_state_changed("paused")
    assert studio_pauses == []
    assert cinema_pauses == []

    window._on_music_playback_state_changed("playing")
    assert studio_pauses == [True]
    assert cinema_pauses == [True]


@pytest.mark.ui
def test_navigating_away_from_studio_pauses_its_audio(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    calls: list[bool] = []
    monkeypatch.setattr(window.studio_page, "pause", lambda: calls.append(True))

    focus_requests: list[bool] = []
    monkeypatch.setattr(
        window,
        "_pause_music_for_studio",
        lambda: focus_requests.append(True),
    )
    window.navigation_panel.request_navigation("Studio")
    assert calls == []
    assert focus_requests == [True]

    window.navigation_panel.request_navigation("Music")
    assert calls == [True]
