from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_workspace_and_command_palette_shortcuts_target_velvet_vault(
    qtbot, tmp_path: Path
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    window.raise_()
    qtbot.waitUntil(window.isActiveWindow)

    qtbot.keyClick(
        window.vault_view,
        Qt.Key.Key_5,
        modifier=Qt.KeyboardModifier.ControlModifier,
    )
    assert window._active_workspace == "Analytics"

    qtbot.keyClick(
        window.vault_view,
        Qt.Key.Key_K,
        modifier=Qt.KeyboardModifier.ControlModifier,
    )
    qtbot.waitUntil(
        lambda: window.vault_view.page().runJavaScript(
            'document.getElementById("command-modal").classList.contains("hidden")',
            lambda hidden: setattr(window, "_command_modal_hidden", hidden),
        )
        or getattr(window, "_command_modal_hidden", True) is False,
        timeout=5000,
    )


@pytest.mark.ui
def test_playback_shortcuts_are_registered_for_the_shared_controller(
    qtbot, tmp_path: Path
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    shortcuts = {
        shortcut.key().toString()
        for shortcut in window._navigation_shortcuts
    }

    assert {"Ctrl+Alt+Space", "Ctrl+Alt+Left", "Ctrl+Alt+Right"} <= shortcuts
