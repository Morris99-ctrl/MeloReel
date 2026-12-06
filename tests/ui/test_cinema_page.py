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
        assert page.movies_table.columnCount() == 8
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


@pytest.mark.ui
def test_cinema_continue_watching_filter_shows_progress_and_resume_position(
    qtbot,
    tmp_path: Path,
) -> None:
    from meloreel.cinema.watch_history import MovieWatchService

    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Arrival (2016).mkv").write_bytes(b"movie")
    (root / "Fresh Film (2024).mp4").write_bytes(b"new movie")
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    service = MovieLibraryService(database, tmp_path / "artwork" / "movies")
    location_id = service.add_location(root)
    service.scan_location(location_id)
    movies = {movie.title: movie for movie in service.list_movies(location_id=location_id)}
    movie = movies["Arrival"]
    watch_service = MovieWatchService(database)
    session_id = watch_service.begin(movie.id, 3600.0)
    watch_service.finish(
        session_id, 3600.0, completed=False, duration_seconds=7200.0
    )
    watch_service.update_runtime(movie.id, 7200.0)

    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()
    try:
        continue_index = page.filter_combo.findData("continue_watching")
        assert continue_index >= 0
        page.filter_combo.setCurrentIndex(continue_index)

        assert page.movies_table.rowCount() == 1
        assert page.movies_table.item(0, 0).text() == "Arrival"
        assert page.movies_table.item(0, 4).text() == "50% · 1:00:00 / 2:00:00"
        assert "50% watched" in page.movies_table.item(0, 4).toolTip()
        assert page.play_button.text() == "▶  Resume movie"
        assert page.resume_progress_label.text() == (
            "Resume at 1:00:00 · 1:00:00 remaining"
        )
        assert page.resume_progress_bar.value() == 50
        assert page.resume_progress_bar.isVisible()
    finally:
        page.shutdown()
        database.close()



@pytest.mark.ui
def test_cinema_page_facets_sorting_and_library_statistics(qtbot, tmp_path: Path) -> None:
    from sqlalchemy import select
    from meloreel.database.models import Movie, MovieWatchSession

    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Drama Film (2001).mp4").write_bytes(b"drama")
    (root / "Science Film (2022).mkv").write_bytes(b"science")
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    service = MovieLibraryService(database, tmp_path / "artwork" / "movies")
    service.scan_location(service.add_location(root))
    with database.session() as session:
        records = {m.title: m for m in session.scalars(select(Movie)).all()}
        records["Drama Film"].genres_json = '["Drama", "Mystery"]'
        records["Science Film"].genres_json = '["Science Fiction"]'
        records["Drama Film"].is_watched = True
        records["Drama Film"].user_rating = 9.0
        session.add(MovieWatchSession(
            movie_id=records["Drama Film"].id, watched_seconds=5400.0
        ))
    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()
    try:
        assert page.movies_table.columnCount() == 8
        assert page.genre_combo.findData("Drama") >= 0
        assert page.year_combo.findData(2001) >= 0
        assert "2 movies" in page.stats_label.text()
        assert "1 watched" in page.stats_label.text()
        assert "1 sessions" in page.stats_label.text()
        page.genre_combo.setCurrentIndex(page.genre_combo.findData("Drama"))
        assert page.movies_table.rowCount() == 1
        assert page.movies_table.item(0, 0).text() == "Drama Film"
        assert page.movies_table.item(0, 6).text() == "1"
        assert page.movies_table.item(0, 7).text() == "1:30:00"
        page.genre_combo.setCurrentIndex(0)
        page.year_combo.setCurrentIndex(page.year_combo.findData(2022))
        assert page.movies_table.rowCount() == 1
        assert page.movies_table.item(0, 0).text() == "Science Film"
        page.year_combo.setCurrentIndex(0)
        page.filter_combo.setCurrentIndex(page.filter_combo.findData("watchlist"))
        assert page.movies_table.rowCount() == 0
    finally:
        page.shutdown()
        database.close()
