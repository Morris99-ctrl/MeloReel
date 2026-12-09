from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_main_window_owns_one_velvet_vault_view(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    assert window.windowTitle() == "MeloReel"
    assert window.vault_view.objectName() == "vaultAppView"
    assert window.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    assert window.centralWidget().layout().count() == 1


@pytest.mark.ui
def test_closing_main_window_destroys_its_webengine_page(
    qtbot, tmp_path: Path
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    destroyed: list[bool] = []
    window.vault_view.page().destroyed.connect(lambda *_args: destroyed.append(True))

    assert window.close()
    qtbot.waitUntil(lambda: destroyed == [True], timeout=5000)
