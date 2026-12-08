from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton

from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_cinema_navigation_opens_real_movie_library(qtbot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    window.show()

    button: QPushButton = window.navigation_buttons["Cinema"]
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    assert window.cinema_page is not None
    assert window.page_stack.currentWidget() is window.cinema_page
    assert window.cinema_page.movies_table.columnCount() == 8
    assert [
        window.cinema_page.movies_table.horizontalHeaderItem(column).text()
        for column in range(window.cinema_page.movies_table.columnCount())
    ] == [
        "Movie", "Year", "Runtime", "Genres", "Progress", "Rating",
        "Sessions", "Time watched",
    ]
    assert window.cinema_page.objectName() == "cinemaPage"
    assert window.property("activeWorkspace") == "cinema"
    assert window.cinema_page.property("workspace") == "cinema"
    assert window.player_bar.property("workspace") == "music"
