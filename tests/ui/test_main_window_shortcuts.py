from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.music.library import TrackListItem
from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_section_shortcuts_and_global_command_palette(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    window.raise_()
    qtbot.waitUntil(window.isActiveWindow)

    # Deliver shortcuts through a visible child of the active top-level window.
    shortcut_target = window.navigation_buttons["Home"]
    shortcut_target.setFocus()
    qtbot.keyClick(
        shortcut_target,
        Qt.Key.Key_4,
        modifier=Qt.KeyboardModifier.ControlModifier,
    )
    assert window.page_stack.currentWidget() is window.analytics_page

    shortcut_target = window.navigation_buttons["Analytics"]
    shortcut_target.setFocus()
    qtbot.keyClick(
        shortcut_target,
        Qt.Key.Key_K,
        modifier=Qt.KeyboardModifier.ControlModifier,
    )
    assert window.command_palette.isVisible()
    assert window.command_palette.focusProxy() is window.command_palette.search_edit

    # The previous direct-search workflow remains available as a palette action.
    window.command_palette.search_edit.setText("Search Music")
    qtbot.waitUntil(
        lambda: (
            window.command_palette.results_list.count() == 1
            and "Search Music" in window.command_palette.results_list.item(0).text()
        )
    )
    qtbot.keyClick(window.command_palette.search_edit, Qt.Key.Key_Return)
    assert window.page_stack.currentWidget() is window.music_page
    assert window.music_page is not None
    qtbot.waitUntil(lambda: window.music_page.search_edit.hasFocus(), timeout=1500)


@pytest.mark.ui
def test_playback_shortcuts_toggle_and_change_tracks(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    window.raise_()
    qtbot.waitUntil(window.isActiveWindow)

    tracks = [
        TrackListItem(
            id=index,
            title=f"Track {index}",
            artist="Shortcut Artist",
            album="Shortcut Album",
            genres="",
            duration_seconds=180.0,
            path=f"C:/Music/shortcut-{index}.mp3",
            artwork_path=None,
            mime_type="audio/mpeg",
            codec="mp3",
        )
        for index in (1, 2)
    ]
    window.playback_controller.queue.set_tracks(tracks)
    loaded_track_ids: list[int] = []
    window.playback_controller._load_current = (
        lambda *, autoplay: loaded_track_ids.append(
            window.playback_controller.current_track.id
        )
    )
    play_calls: list[str] = []
    window.playback_controller.play = lambda: play_calls.append("play")

    shortcut_target = window.navigation_buttons["Home"]
    shortcut_target.setFocus()
    modifiers = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
    qtbot.keyClick(shortcut_target, Qt.Key.Key_Right, modifier=modifiers)
    assert window.playback_controller.current_track.id == 2
    assert loaded_track_ids == [2]

    qtbot.keyClick(shortcut_target, Qt.Key.Key_Left, modifier=modifiers)
    assert window.playback_controller.current_track.id == 1
    assert loaded_track_ids == [2, 1]

    qtbot.keyClick(shortcut_target, Qt.Key.Key_Space, modifier=modifiers)
    assert play_calls == ["play"]
