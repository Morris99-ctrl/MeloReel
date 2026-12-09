from pathlib import Path

import pytest

from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_cinema_workspace_is_available_in_the_unified_view(
    qtbot, tmp_path: Path
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    qtbot.waitUntil(lambda: window.vault_view.is_loaded, timeout=15000)
    assert "view-cinema" in window.vault_view.html_path.read_text(encoding="utf-8")
    window._show_page("Cinema")
    assert window._active_workspace == "Cinema"
