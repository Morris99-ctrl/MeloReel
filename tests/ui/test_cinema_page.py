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
        assert page.relocate_folder_button.text() == "Relocate Folder"
        assert not page.relocate_folder_button.isEnabled()
        assert page.scan_button.text() == "Scan Selected"
        assert page.movies_table.columnCount() == 8
        assert page.history_button.isEnabled()
        assert page.recommendations_button.isEnabled()
        assert page.collection_combo.currentData() is None
        assert page.manage_collections_button.isEnabled()
        assert page.add_to_collection_button.isEnabled() is False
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


@pytest.mark.ui
def test_recommendations_dialog_opens_movie_and_resets_browse_filters(
    qtbot, tmp_path: Path, monkeypatch,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QListWidget, QPushButton
    from sqlalchemy import select

    from meloreel.database.models import Movie

    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Favourite Drama (2020).mp4").write_bytes(b"favourite")
    (root / "Drama Discovery (2024).mkv").write_bytes(b"discovery")
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    service = MovieLibraryService(database, tmp_path / "artwork" / "movies")
    location_id = service.add_location(root)
    service.scan_location(location_id)
    with database.session() as session:
        movies = {
            movie.title: movie
            for movie in session.scalars(select(Movie)).all()
        }
        favourite = movies["Favourite Drama"]
        favourite.genres_json = '["Drama"]'
        favourite.user_rating = 9.0
        favourite.is_watched = True
        favourite.last_watched_at = favourite.added_at
        discovery = movies["Drama Discovery"]
        discovery.genres_json = '["Drama"]'
        discovery_id = discovery.id

    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()
    try:
        watched_index = page.filter_combo.findData("watched")
        page.filter_combo.setCurrentIndex(watched_index)
        assert page.movies_table.rowCount() == 1

        def open_first_recommendation(dialog):
            recommendation_list = dialog.findChild(
                QListWidget, "movieRecommendationsList"
            )
            assert recommendation_list is not None
            assert recommendation_list.count() == 1
            recommendation_list.setCurrentRow(0)
            view_button = dialog.findChild(
                QPushButton, "viewRecommendationButton"
            )
            assert view_button is not None and view_button.isEnabled()
            view_button.click()
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(QDialog, "exec", open_first_recommendation)
        qtbot.mouseClick(page.recommendations_button, Qt.MouseButton.LeftButton)

        assert page._selected_movie_id() == discovery_id
        assert page.detail_title.text() == "Drama Discovery"
        assert page.filter_combo.currentData() == "all"
        assert page.genre_combo.currentData() is None
        assert page.year_combo.currentData() is None
        assert page.search_input.text() == ""
        assert page.status_label.text() == "Recommendation selected: Drama Discovery"
    finally:
        page.shutdown()
        database.close()



@pytest.mark.ui
def test_cinema_collection_search_reorder_and_remove_controls(
    qtbot, tmp_path: Path, monkeypatch,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QInputDialog

    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Alpha (2020).mp4").write_bytes(b"alpha")
    (root / "Bravo (2021).mkv").write_bytes(b"bravo")
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    library = MovieLibraryService(database, tmp_path / "artwork" / "movies")
    location_id = library.add_location(root)
    library.scan_location(location_id)
    movies = {movie.title: movie.id for movie in library.list_movies(location_id=location_id)}

    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()
    try:
        collection_id = page.collection_service.create_collection("Road Trip")
        page.collection_service.add_movie(collection_id, movies["Alpha"])
        page.collection_service.add_movie(collection_id, movies["Bravo"])
        page._refresh_collections()
        page.collection_combo.setCurrentIndex(page.collection_combo.findData(collection_id))

        assert page.sort_combo.currentData() == "collection_order"
        assert [
            page.movies_table.item(row, 0).text()
            for row in range(page.movies_table.rowCount())
        ] == ["Alpha", "Bravo"]

        page.search_input.setText("Bravo")
        assert page.movies_table.rowCount() == 1
        assert page.movies_table.item(0, 0).text() == "Bravo"
        page.search_input.clear()

        page.movies_table.selectRow(1)
        assert page.move_collection_up_button.isEnabled()
        qtbot.mouseClick(page.move_collection_up_button, Qt.MouseButton.LeftButton)
        assert [
            page.movies_table.item(row, 0).text()
            for row in range(page.movies_table.rowCount())
        ] == ["Bravo", "Alpha"]

        page.movies_table.selectRow(0)
        assert page.remove_from_collection_button.isEnabled()
        qtbot.mouseClick(page.remove_from_collection_button, Qt.MouseButton.LeftButton)
        assert [
            page.movies_table.item(row, 0).text()
            for row in range(page.movies_table.rowCount())
        ] == ["Alpha"]
        assert page.collection_service.contains_movie(collection_id, movies["Alpha"])
        assert not page.collection_service.contains_movie(collection_id, movies["Bravo"])

        page.collection_combo.setCurrentIndex(page.collection_combo.findData(None))
        page.movies_table.selectRow(1)
        monkeypatch.setattr(QInputDialog, "getItem", lambda *args, **kwargs: ("Road Trip", True))
        qtbot.mouseClick(page.add_to_collection_button, Qt.MouseButton.LeftButton)
        assert page.collection_service.contains_movie(collection_id, movies["Bravo"])

        page.collection_combo.setCurrentIndex(page.collection_combo.findData(collection_id))
        assert [
            page.movies_table.item(row, 0).text()
            for row in range(page.movies_table.rowCount())
        ] == ["Alpha", "Bravo"]
    finally:
        page.shutdown()
        database.close()


@pytest.mark.ui
def test_manage_collections_dialog_creates_collection_with_description(
    qtbot, tmp_path: Path, monkeypatch,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QInputDialog, QPushButton

    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Arrival (2016).mkv").write_bytes(b"movie")
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    library = MovieLibraryService(database, tmp_path / "artwork" / "movies")
    library.scan_location(library.add_location(root))

    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()
    try:
        monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("Weekend Picks", True))
        monkeypatch.setattr(
            QInputDialog,
            "getMultiLineText",
            lambda *args, **kwargs: ("Films for Friday", True),
        )

        def run_manager(dialog):
            new_button = dialog.findChild(QPushButton, "newMovieCollectionButton")
            assert new_button is not None
            new_button.click()
            dialog.accept()
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(QDialog, "exec", run_manager)
        qtbot.mouseClick(page.manage_collections_button, Qt.MouseButton.LeftButton)

        collections = page.collection_service.list_collections()
        assert len(collections) == 1
        assert collections[0].name == "Weekend Picks"
        assert collections[0].description == "Films for Friday"
        assert page.collection_combo.findData(collections[0].id) >= 0
    finally:
        page.shutdown()
        database.close()



@pytest.mark.ui
def test_collection_progress_summary_and_collection_sorting(
    qtbot, tmp_path: Path,
) -> None:
    from sqlalchemy import select

    from meloreel.database.models import Movie, MovieWatchSession

    root = tmp_path / "Movies"
    root.mkdir()
    for filename in ("Drama Film (2001).mp4", "Science Film (2022).mkv", "Classic Film (1980).mp4"):
        (root / filename).write_bytes(filename.encode("utf-8"))
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    library = MovieLibraryService(database, tmp_path / "artwork" / "movies")
    location_id = library.add_location(root)
    library.scan_location(location_id)
    movies = {
        movie.title: movie.id
        for movie in library.list_movies(location_id=location_id)
    }

    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()
    try:
        weekend_id = page.collection_service.create_collection("Weekend Picks")
        classics_id = page.collection_service.create_collection("Classics")
        page.collection_service.add_movie(weekend_id, movies["Drama Film"])
        page.collection_service.add_movie(weekend_id, movies["Science Film"])
        page.collection_service.add_movie(classics_id, movies["Classic Film"])

        with database.session() as session:
            drama = session.get(Movie, movies["Drama Film"])
            science = session.get(Movie, movies["Science Film"])
            classic = session.get(Movie, movies["Classic Film"])
            assert drama is not None and science is not None and classic is not None
            drama.is_watched = True
            science.last_position_seconds = 1200.0
            classic.is_watched = True
            session.add_all(
                [
                    MovieWatchSession(movie_id=drama.id, watched_seconds=3600.0),
                    MovieWatchSession(movie_id=science.id, watched_seconds=900.0),
                    MovieWatchSession(movie_id=classic.id, watched_seconds=1800.0),
                ]
            )

        page._refresh_collections()
        assert page.collection_sort_combo.findData("completion") >= 0
        page.collection_sort_combo.setCurrentIndex(
            page.collection_sort_combo.findData("completion")
        )
        assert page.collection_combo.itemData(1) == classics_id
        assert page.collection_combo.itemData(2) == weekend_id

        page.collection_combo.setCurrentIndex(page.collection_combo.findData(weekend_id))
        assert "2 saved titles" in page.collection_summary_label.text()
        assert "1 watched" in page.collection_summary_label.text()
        assert "1 in progress" in page.collection_summary_label.text()
        assert "50% complete" in page.collection_progress_bar.format()
        assert page.collection_progress_bar.value() == 50

        page.collection_sort_combo.setCurrentIndex(
            page.collection_sort_combo.findData("most_watched")
        )
        assert page.collection_combo.currentData() == weekend_id
        assert page.collection_combo.itemData(1) == weekend_id
        assert "1:15:00" in page.collection_summary_label.text()
    finally:
        page.shutdown()
        database.close()

@pytest.mark.ui
def test_relocate_movie_folder_updates_the_registered_root(
    qtbot, tmp_path: Path, monkeypatch,
) -> None:
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    old_root = tmp_path / "MoviesBefore"
    old_root.mkdir()
    new_root = tmp_path / "MoviesAfter"
    new_root.mkdir()
    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    location_id = page.service.add_location(old_root)
    page._refresh_locations(preferred_id=location_id)
    page.show()

    monkeypatch.setattr(
        QFileDialog, "getExistingDirectory", lambda *args: str(new_root)
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args: QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *args: QMessageBox.StandardButton.Ok,
    )

    try:
        assert page.relocate_folder_button.isEnabled()
        page.relocate_folder_button.click()

        assert page.location_combo.currentData() == location_id
        assert page.location_combo.currentText() == str(new_root.resolve())
        assert "0 of 0 indexed movie(s)" in page.status_label.text()
    finally:
        page.shutdown()
        database.close()

@pytest.mark.ui
def test_cinema_relocate_action_enables_when_a_specific_library_is_selected(
    qtbot, tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    root = tmp_path / "Movies"
    root.mkdir()
    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    location_id = page.service.add_location(root)
    page._refresh_locations()

    try:
        assert page.location_combo.currentData() is None
        assert page.relocate_folder_button.isEnabled() is False

        page.location_combo.setCurrentIndex(page.location_combo.findData(location_id))

        assert page.location_combo.currentData() == location_id
        assert page.relocate_folder_button.isEnabled() is True
    finally:
        page.shutdown()
        database.close()

