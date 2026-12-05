from pathlib import Path

from sqlalchemy import select

from meloreel.cinema.library import MovieLibraryService
from meloreel.cinema.watch_history import MovieWatchService
from meloreel.database.connection import Database
from meloreel.database.models import Movie, MovieWatchSession


def create_movie(tmp_path: Path):
    root = tmp_path / "Movies"
    root.mkdir()
    (root / "Arrival (2016).mkv").write_bytes(b"movie")
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    library = MovieLibraryService(database, tmp_path / "artwork")
    location_id = library.add_location(root)
    library.scan_location(location_id)
    movie = library.list_movies(location_id=location_id)[0]
    return database, movie


def test_watch_session_checkpoint_resume_and_completion(tmp_path: Path) -> None:
    database, movie = create_movie(tmp_path)
    try:
        service = MovieWatchService(database)
        session_id = service.begin(movie.id, 125.0)
        service.checkpoint(session_id, 128.0, 2.5)
        assert service.finish(session_id, 6960.0, duration_seconds=6960.0) is True

        with database.session() as session:
            saved_movie = session.get(Movie, movie.id)
            saved_session = session.get(MovieWatchSession, session_id)
        assert saved_movie is not None and saved_movie.is_watched is True
        assert saved_movie.last_position_seconds == 0
        assert saved_session is not None and saved_session.completed is True
        assert saved_session.watched_seconds == 2.5
        assert len(service.list_history()) == 1
    finally:
        database.close()


def test_incomplete_watch_session_preserves_resume_position(tmp_path: Path) -> None:
    database, movie = create_movie(tmp_path)
    try:
        service = MovieWatchService(database)
        session_id = service.begin(movie.id, 40.0)
        service.checkpoint(session_id, 48.0, 7.0)
        service.finish(session_id, 48.0, completed=False, duration_seconds=6960.0)
        saved = MovieLibraryService(database, tmp_path / "artwork").get_movie(movie.id)
        assert saved is not None
        assert saved.last_position_seconds == 48.0
        assert saved.is_watched is False
    finally:
        database.close()


def test_interrupted_watch_sessions_are_closed_on_recovery(tmp_path: Path) -> None:
    database, movie = create_movie(tmp_path)
    try:
        service = MovieWatchService(database)
        session_id = service.begin(movie.id, 33.0)
        service.checkpoint(session_id, 39.0, 5.0)
        assert service.recover_interrupted_sessions() == 1
        with database.session() as session:
            saved_session = session.get(MovieWatchSession, session_id)
            saved_movie = session.get(Movie, movie.id)
        assert saved_session is not None and saved_session.ended_at is not None
        assert saved_movie is not None and saved_movie.last_position_seconds == 39.0
        assert service.recover_interrupted_sessions() == 0
    finally:
        database.close()


def test_player_duration_updates_movie_runtime(tmp_path: Path) -> None:
    database, movie = create_movie(tmp_path)
    try:
        service = MovieWatchService(database)
        service.update_runtime(movie.id, 7123.5)
        with database.session() as session:
            saved = session.get(Movie, movie.id)
        assert saved is not None
        assert saved.runtime_seconds == 7123.5
    finally:
        database.close()
