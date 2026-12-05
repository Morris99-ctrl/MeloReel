from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Movie
from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_main_window_uses_live_home_dashboard(qtbot, tmp_path: Path) -> None:
    database_path = tmp_path / "meloreel.db"
    window = MainWindow(database_path)
    qtbot.addWidget(window)
    window.show()

    assert window.home_page is not None
    assert window.page_stack.currentWidget() is window.home_page
    assert window.home_page.metric_values["movies"].text() == "0"

    with window.database.session() as session:
        location = LibraryLocation(path="/test/movies", media_type="movie")
        session.add(location)
        session.flush()
        session.add(
            Movie(
                library_location_id=location.id,
                path="/test/movies/Example.mkv",
                file_size=100,
                modified_at_ns=100,
                title="Example Movie",
                added_at=datetime(2026, 12, 5, tzinfo=UTC),
            )
        )

    qtbot.mouseClick(window.navigation_buttons["Music"], Qt.MouseButton.LeftButton)
    qtbot.mouseClick(window.navigation_buttons["Home"], Qt.MouseButton.LeftButton)

    assert window.home_page.metric_values["movies"].text() == "1"
    assert window.home_page.recent_movies_table.rowCount() == 1
    assert window.home_page.recent_movies_table.item(0, 0).text() == "Example Movie"
