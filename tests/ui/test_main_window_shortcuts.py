from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_section_shortcuts_and_direct_music_search(qtbot, tmp_path: Path) -> None:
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
    assert window.page_stack.currentWidget() is window.music_page
    assert window.music_page is not None
    assert window.music_page.search_edit.hasFocus()
