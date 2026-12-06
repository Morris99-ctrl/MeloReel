from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_section_shortcuts_and_direct_music_search(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    qtbot.keyClick(
        window,
        Qt.Key.Key_4,
        modifier=Qt.KeyboardModifier.ControlModifier,
    )
    assert window.page_stack.currentWidget() is window.analytics_page

    qtbot.keyClick(
        window,
        Qt.Key.Key_K,
        modifier=Qt.KeyboardModifier.ControlModifier,
    )
    assert window.page_stack.currentWidget() is window.music_page
    assert window.music_page is not None
    assert window.music_page.search_edit.hasFocus()
