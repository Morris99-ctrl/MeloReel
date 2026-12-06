from pathlib import Path

import pytest
from sqlalchemy import select

from meloreel.cinema.library import MovieLibraryService
from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Movie


def make_service(tmp_path: Path) -> tuple[Database, MovieLibraryService]:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    return database, MovieLibraryService(database, tmp_path / "artwork")


def test_add_movie_location_and_scan_indexes_release_metadata(tmp_path: Path) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    (root / "The.Matrix.1999.1080p.BluRay.mkv").write_bytes(b"fake movie bytes")
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        result = service.scan_location(location_id)
        movies = service.list_movies(location_id=location_id)

        assert result.files_found == 1
        assert result.files_added == 1
        assert result.files_failed == 0
        assert len(movies) == 1
        assert movies[0].title == "The Matrix"
        assert movies[0].year == 1999
    finally:
        database.close()


def test_scan_is_incremental_and_sidecar_edit_triggers_metadata_refresh(tmp_path: Path) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    movie_path = root / "Arrival (2016).mkv"
    movie_path.write_bytes(b"movie")
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        first = service.scan_location(location_id)
        second = service.scan_location(location_id)
        assert first.files_added == 1
        assert second.files_unchanged == 1

        movie_path.with_suffix(".nfo").write_text(
            "<movie><title>Arrival</title><year>2016</year><plot>First contact.</plot></movie>",
            encoding="utf-8",
        )
        third = service.scan_location(location_id)
        movie = service.list_movies(location_id=location_id)[0]
        assert third.files_updated == 1
        assert movie.overview == "First contact."
    finally:
        database.close()


def test_scan_marks_missing_movies_unavailable_without_deleting_record(tmp_path: Path) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    path = root / "Example (2021).mp4"
    path.write_bytes(b"video")
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        service.scan_location(location_id)
        with database.session() as session:
            movie_id = session.scalar(select(Movie.id).where(Movie.path == str(path.resolve())))
        path.unlink()
        service.scan_location(location_id)
        with database.session() as session:
            saved = session.get(Movie, movie_id)
        assert saved is not None
        assert saved.is_available is False
    finally:
        database.close()


def test_same_directory_cannot_be_registered_as_both_music_and_movies(tmp_path: Path) -> None:
    root = tmp_path / "Shared"
    root.mkdir()
    database, service = make_service(tmp_path)
    try:
        with database.session() as session:
            session.add(LibraryLocation(path=str(root.resolve()), media_type="music"))
        with pytest.raises(ValueError, match="music library"):
            service.add_location(root)
    finally:
        database.close()


def test_watchlist_and_rating_state_are_preserved(tmp_path: Path) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Example (2021).mkv").write_bytes(b"video")
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        service.scan_location(location_id)
        movie = service.list_movies(location_id=location_id)[0]
        service.set_watchlisted(movie.id, True)
        service.set_rating(movie.id, 8.5)
        updated = service.list_movies(location_id=location_id)[0]
        assert updated.is_watchlisted is True
        assert updated.user_rating == 8.5
        with pytest.raises(ValueError, match="between 0 and 10"):
            service.set_rating(movie.id, 11)
    finally:
        database.close()


def test_watchlist_and_watched_filters(tmp_path: Path) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    (root / "A (2020).mp4").write_bytes(b"a")
    (root / "B (2021).mp4").write_bytes(b"b")
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        service.scan_location(location_id)
        movies = service.list_movies(location_id=location_id)
        service.set_watchlisted(movies[0].id, True)
        service.mark_watched(movies[1].id, True)
        assert len(service.list_movies(location_id=location_id, filter_mode="watchlist")) == 1
        assert len(service.list_movies(location_id=location_id, filter_mode="watched")) == 1
        assert len(service.list_movies(location_id=location_id, filter_mode="unwatched")) == 1
    finally:
        database.close()


def test_metadata_refresh_preserves_personal_movie_state(tmp_path: Path) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    path = root / "Arrival (2016).mkv"
    path.write_bytes(b"movie")
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        service.scan_location(location_id)
        movie = service.list_movies(location_id=location_id)[0]
        service.set_watchlisted(movie.id, True)
        service.set_rating(movie.id, 9.0)
        service.mark_watched(movie.id, True)
        path.with_suffix(".nfo").write_text(
            "<movie><title>Arrival</title><year>2016</year><plot>Updated plot.</plot></movie>",
            encoding="utf-8",
        )
        service.scan_location(location_id)
        refreshed = service.get_movie(movie.id)
        assert refreshed is not None
        assert refreshed.overview == "Updated plot."
        assert refreshed.is_watchlisted is True
        assert refreshed.is_watched is True
        assert refreshed.user_rating == 9.0
    finally:
        database.close()


def test_scanner_caches_generic_poster_jpg(tmp_path: Path) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Movie.mp4").write_bytes(b"video")
    (root / "poster.jpg").write_bytes(b"\xff\xd8\xff" + b"poster")
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        result = service.scan_location(location_id)
        movie = service.list_movies(location_id=location_id)[0]
        assert result.files_added == 1
        assert movie.poster_path is not None
        assert Path(movie.poster_path).is_file()
    finally:
        database.close()


def test_continue_watching_filter_returns_only_unwatched_movies_with_progress(
    tmp_path: Path,
) -> None:
    from meloreel.cinema.watch_history import MovieWatchService

    root = tmp_path / "Movies"
    root.mkdir()
    (root / "In Progress (2020).mp4").write_bytes(b"in progress")
    (root / "Completed (2021).mp4").write_bytes(b"completed")
    (root / "Not Started (2022).mp4").write_bytes(b"not started")
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        service.scan_location(location_id)
        movies = {movie.title: movie for movie in service.list_movies(location_id=location_id)}
        watch_service = MovieWatchService(database)

        in_progress = movies["In Progress"]
        session_id = watch_service.begin(in_progress.id, 900.0)
        watch_service.finish(
            session_id, 900.0, completed=False, duration_seconds=3600.0
        )

        completed = movies["Completed"]
        session_id = watch_service.begin(completed.id, 1800.0)
        watch_service.finish(
            session_id, 3600.0, completed=True, duration_seconds=3600.0
        )

        continuing = service.list_movies(
            location_id=location_id, filter_mode="continue_watching"
        )
        assert [movie.title for movie in continuing] == ["In Progress"]
        assert continuing[0].last_position_seconds == 900.0
        assert continuing[0].is_watched is False
    finally:
        database.close()
