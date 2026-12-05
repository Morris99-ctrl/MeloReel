from pathlib import Path

import pytest

from meloreel.cinema.library import MovieLibraryService
from meloreel.database.connection import Database
from meloreel.ui.cinema.page import CinemaLibraryPage


@pytest.mark.ui
def test_cinema_page_exposes_library_and_watch_controls(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()
    try:
        assert page.location_combo is not None
        assert page.add_folder_button.text() == "+ Add Movie Folder"
        assert page.scan_button.text() == "Scan Selected"
        assert page.movies_table.columnCount() == 6
        assert page.history_button.isEnabled()
        assert page.play_button.isEnabled() is False
    finally:
        page.shutdown()
        database.close()


@pytest.mark.ui
def test_cinema_page_refreshes_scanned_movie_into_table(qtbot, tmp_path: Path) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Arrival (2016).mkv").write_bytes(b"movie")
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    service = MovieLibraryService(database, tmp_path / "artwork" / "movies")
    location_id = service.add_location(root)
    service.scan_location(location_id)

    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()
    try:
        page._refresh_locations(preferred_id=location_id)
        page._refresh_movies()
        assert page.movies_table.rowCount() == 1
        assert page.movies_table.item(0, 0).text() == "Arrival"
        assert page.play_button.isEnabled()
    finally:
        page.shutdown()
        database.close()
