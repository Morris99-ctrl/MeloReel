from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import select

from meloreel.cinema.library import MovieLibraryService
from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Movie, MovieWatchSession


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



def test_library_facets_filter_and_sort_using_existing_movie_metadata(tmp_path: Path) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    for filename in ("Alpha (2001).mp4", "Bravo (2002).mkv", "Charlie (2003).mp4"):
        (root / filename).write_bytes(filename.encode())
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        service.scan_location(location_id)
        with database.session() as session:
            movies = {movie.title: movie for movie in session.scalars(select(Movie)).all()}
            movies["Alpha"].genres_json = '["Drama", "Thriller"]'
            movies["Bravo"].genres_json = '["Drama", "Sci-Fi"]'
            movies["Charlie"].genres_json = '["Dramedy"]'
            movies["Alpha"].added_at = datetime(2026, 1, 1, tzinfo=UTC)
            movies["Bravo"].added_at = datetime(2026, 2, 1, tzinfo=UTC)
            movies["Charlie"].added_at = datetime(2026, 3, 1, tzinfo=UTC)
            movies["Alpha"].user_rating, movies["Bravo"].user_rating = 7.0, 9.0
            movies["Charlie"].user_rating = 8.0
            records = (
                ("Alpha", datetime(2026, 4, 1, tzinfo=UTC), 1, 900.0),
                ("Bravo", datetime(2026, 5, 1, tzinfo=UTC), 2, 3600.0),
                ("Charlie", datetime(2026, 6, 1, tzinfo=UTC), 1, 1800.0),
            )
            for title, watched_at, count, seconds in records:
                movie = movies[title]
                movie.last_watched_at = watched_at
                for _ in range(count):
                    session.add(MovieWatchSession(
                        movie_id=movie.id, started_at=watched_at, ended_at=watched_at,
                        watched_seconds=seconds / count,
                    ))
        assert service.list_genres(location_id=location_id) == [
            "Drama", "Dramedy", "Sci-Fi", "Thriller"
        ]
        assert service.list_years(location_id=location_id) == [2003, 2002, 2001]
        assert [m.title for m in service.list_movies(location_id=location_id, genre="Drama")] == [
            "Alpha", "Bravo"
        ]
        assert service.list_movies(location_id=location_id, genre="Dram", year=2003) == []
        assert [m.title for m in service.list_movies(location_id=location_id, year=2002)] == ["Bravo"]
        assert [m.title for m in service.list_movies(location_id=location_id, sort_by="recently_added")] == [
            "Charlie", "Bravo", "Alpha"
        ]
        assert [m.title for m in service.list_movies(location_id=location_id, sort_by="recently_watched")] == [
            "Charlie", "Bravo", "Alpha"
        ]
        most_watched = service.list_movies(location_id=location_id, sort_by="most_watched")
        assert [m.title for m in most_watched] == ["Bravo", "Charlie", "Alpha"]
        assert most_watched[0].watch_count == 2
        assert most_watched[0].total_watched_seconds == 3600.0
        assert [m.title for m in service.list_movies(location_id=location_id, sort_by="highest_rated")] == [
            "Bravo", "Charlie", "Alpha"
        ]
        assert [m.title for m in service.list_movies(location_id=location_id, sort_by="year")] == [
            "Charlie", "Bravo", "Alpha"
        ]
    finally:
        database.close()


def test_library_statistics_aggregate_only_available_movies_and_real_sessions(
    tmp_path: Path,
) -> None:
    root = tmp_path / "Movies"
    root.mkdir()
    first_path, second_path = root / "First (2020).mp4", root / "Second (2021).mp4"
    first_path.write_bytes(b"first")
    second_path.write_bytes(b"second")
    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(root)
        service.scan_location(location_id)
        movies = {movie.title: movie for movie in service.list_movies(location_id=location_id)}
        service.mark_watched(movies["First"].id, True)
        service.set_watchlisted(movies["Second"].id, True)
        with database.session() as session:
            session.add_all([
                MovieWatchSession(movie_id=movies["First"].id, watched_seconds=1200.0),
                MovieWatchSession(movie_id=movies["First"].id, watched_seconds=300.0),
            ])
        stats = service.get_statistics(location_id=location_id)
        assert (stats.movie_count, stats.watched_count, stats.watchlist_count) == (2, 1, 1)
        assert stats.session_count == 2
        assert stats.total_watched_seconds == 1500.0
        first_path.unlink()
        service.scan_location(location_id)
        available_stats = service.get_statistics(location_id=location_id)
        assert available_stats.movie_count == 1
        assert available_stats.session_count == 0
    finally:
        database.close()

def test_relocate_movie_library_preserves_movie_and_watch_history(
    tmp_path: Path,
) -> None:
    from meloreel.cinema.watch_history import MovieWatchService

    old_root = tmp_path / "MoviesBefore"
    old_file = old_root / "Feature Films" / "Arrival (2016).mkv"
    old_file.parent.mkdir(parents=True)
    old_file.write_bytes(b"same movie bytes")
    new_root = tmp_path / "MoviesAfter"
    new_file = new_root / "Feature Films" / old_file.name

    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(old_root)
        service.scan_location(location_id)
        movie = service.list_movies(location_id=location_id)[0]
        service.set_watchlisted(movie.id, True)
        service.set_rating(movie.id, 8.5)

        watch_service = MovieWatchService(database)
        session_id = watch_service.begin(movie.id, 600.0)
        watch_service.finish(
            session_id, 900.0, completed=False, duration_seconds=3600.0
        )

        old_root.rename(new_root)
        result = service.relocate_location(location_id, new_root)

        assert result.records_updated == 1
        assert result.files_found == 1
        assert result.files_missing == 0
        assert result.files_size_changed == 0

        with database.session() as session:
            saved = session.get(Movie, movie.id)
            assert saved is not None
            assert saved.path == str(new_file.resolve())
            assert saved.library_location_id == location_id
            assert saved.is_available is True
            assert saved.is_watchlisted is True
            assert saved.user_rating == 8.5
            assert saved.last_position_seconds == 900.0
            assert session.scalar(
                select(MovieWatchSession.id).where(
                    MovieWatchSession.movie_id == movie.id
                )
            ) == session_id

        scan = service.scan_location(location_id)
        assert scan.files_unchanged == 1
        assert not old_file.exists()
        assert new_file.is_file()
    finally:
        database.close()


def test_relocate_movie_library_marks_unmatched_movies_unavailable(
    tmp_path: Path,
) -> None:
    old_root = tmp_path / "MoviesBefore"
    old_root.mkdir()
    missing_file = old_root / "Missing Film (2020).mp4"
    missing_file.write_bytes(b"video")
    kept_file = old_root / "Available Film (2021).mkv"
    kept_file.write_bytes(b"other video")
    new_root = tmp_path / "MoviesAfter"

    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(old_root)
        service.scan_location(location_id)
        old_root.rename(new_root)
        (new_root / missing_file.name).unlink()

        result = service.relocate_location(location_id, new_root)

        assert result.records_updated == 2
        assert result.files_found == 1
        assert result.files_missing == 1
        with database.session() as session:
            records = {
                Path(movie.path).name: movie
                for movie in session.scalars(select(Movie)).all()
            }
            assert records[kept_file.name].is_available is True
            assert records[missing_file.name].is_available is False
            assert records[missing_file.name].path == str(
                (new_root / missing_file.name).resolve()
            )
    finally:
        database.close()


def test_relocate_movie_library_rejects_destination_with_no_matching_media(
    tmp_path: Path,
) -> None:
    old_root = tmp_path / "MoviesBefore"
    old_root.mkdir()
    media_file = old_root / "Example (2021).mkv"
    media_file.write_bytes(b"video")
    destination = tmp_path / "WrongFolder"
    destination.mkdir()

    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(old_root)
        service.scan_location(location_id)

        with pytest.raises(ValueError, match="No indexed media files"):
            service.relocate_location(location_id, destination)

        with database.session() as session:
            location = session.get(LibraryLocation, location_id)
            movie = session.scalar(select(Movie))
            assert location is not None
            assert movie is not None
            assert location.path == str(old_root.resolve())
            assert movie.path == str(media_file.resolve())
            assert movie.is_available is True
    finally:
        database.close()


def test_relocate_movie_library_rejects_overlapping_destination(
    tmp_path: Path,
) -> None:
    old_root = tmp_path / "MoviesBefore"
    old_root.mkdir()
    other_root = tmp_path / "OtherMovies"
    destination = other_root / "Nested"
    destination.mkdir(parents=True)

    database, service = make_service(tmp_path)
    try:
        location_id = service.add_location(old_root)
        service.add_location(other_root)
        with pytest.raises(ValueError, match="overlaps another registered"):
            service.relocate_location(location_id, destination)
    finally:
        database.close()

