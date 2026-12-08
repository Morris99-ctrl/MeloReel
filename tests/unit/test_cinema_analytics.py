from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from meloreel.cinema.analytics import CinemaViewingAnalyticsService
from meloreel.cinema.library import MovieLibraryService
from meloreel.database.connection import Database
from meloreel.database.models import Movie, MovieWatchSession


def _database_with_movies(tmp_path: Path) -> tuple[Database, dict[str, int]]:
    root = tmp_path / "Movies"
    root.mkdir()
    for filename in ("Feature A (2020).mkv", "Feature B (2022).mp4"):
        (root / filename).write_bytes(filename.encode("utf-8"))

    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    library = MovieLibraryService(database, tmp_path / "artwork")
    location_id = library.add_location(root)
    library.scan_location(location_id)
    movies = {
        movie.title: movie.id
        for movie in library.list_movies(location_id=location_id)
    }
    assert len(movies) == 2
    with database.session() as session:
        for title, genres in (
            ("Feature A", ["Drama", "Science Fiction"]),
            ("Feature B", ["Drama"]),
        ):
            movie_id = next(
                movie_id for name, movie_id in movies.items() if name.startswith(title)
            )
            movie = session.get(Movie, movie_id)
            assert movie is not None
            movie.genres_json = json.dumps(genres)
    return database, movies


def test_monthly_report_aggregates_movies_genres_and_local_days(tmp_path: Path) -> None:
    database, movies = _database_with_movies(tmp_path)
    service = CinemaViewingAnalyticsService(database)
    zone = ZoneInfo("Africa/Nairobi")
    first_movie = next(movie_id for title, movie_id in movies.items() if title.startswith("Feature A"))
    second_movie = next(movie_id for title, movie_id in movies.items() if title.startswith("Feature B"))
    try:
        with database.session() as session:
            session.add_all(
                [
                    MovieWatchSession(
                        movie_id=first_movie,
                        started_at=datetime(2026, 12, 5, 9, 0, tzinfo=zone).astimezone(UTC),
                        watched_seconds=1200.0,
                    ),
                    MovieWatchSession(
                        movie_id=first_movie,
                        started_at=datetime(2026, 12, 5, 10, 0, tzinfo=zone).astimezone(UTC),
                        watched_seconds=600.0,
                        completed=True,
                    ),
                    MovieWatchSession(
                        movie_id=second_movie,
                        started_at=datetime(2026, 12, 6, 12, 0, tzinfo=zone).astimezone(UTC),
                        watched_seconds=1800.0,
                        completed=True,
                    ),
                ]
            )

        report = service.monthly_report(2026, 12, local_timezone=zone)

        assert report.watched_seconds == 3600.0
        assert report.sessions == 3
        assert report.unique_movies == 2
        assert report.completed_sessions == 2
        assert report.top_movies[0].movie_id == first_movie
        assert report.top_movies[0].watched_seconds == 1800.0
        assert report.top_movies[0].sessions == 2
        assert report.top_movies[0].completions == 1
        assert report.top_genres[0].label == "Drama"
        assert report.top_genres[0].watched_seconds == 2700.0
        assert report.daily[4].watched_seconds == 1800.0
        assert report.daily[5].watched_seconds == 1800.0
        assert len(report.daily) == 31
    finally:
        database.close()


def test_monthly_report_uses_local_calendar_boundaries(tmp_path: Path) -> None:
    database, movies = _database_with_movies(tmp_path)
    service = CinemaViewingAnalyticsService(database)
    zone = ZoneInfo("Africa/Nairobi")
    movie_id = next(iter(movies.values()))
    try:
        with database.session() as session:
            session.add_all(
                [
                    MovieWatchSession(
                        movie_id=movie_id,
                        started_at=datetime(2026, 12, 1, 0, 30, tzinfo=zone).astimezone(UTC),
                        watched_seconds=75.0,
                    ),
                    MovieWatchSession(
                        movie_id=movie_id,
                        started_at=datetime(2026, 11, 30, 23, 59, tzinfo=zone).astimezone(UTC),
                        watched_seconds=95.0,
                    ),
                    MovieWatchSession(
                        movie_id=movie_id,
                        started_at=datetime(2027, 1, 1, 0, 0, tzinfo=zone).astimezone(UTC),
                        watched_seconds=120.0,
                    ),
                ]
            )

        report = service.monthly_report(2026, 12, local_timezone=zone)

        assert report.watched_seconds == 75.0
        assert report.sessions == 1
        assert report.daily[0].watched_seconds == 75.0
    finally:
        database.close()


def test_empty_month_returns_zero_totals_and_complete_calendar(tmp_path: Path) -> None:
    database, _movies = _database_with_movies(tmp_path)
    try:
        report = CinemaViewingAnalyticsService(database).monthly_report(
            2026, 2, local_timezone=ZoneInfo("Africa/Nairobi")
        )
        assert report.watched_seconds == 0.0
        assert report.sessions == 0
        assert report.unique_movies == 0
        assert report.completed_sessions == 0
        assert len(report.daily) == 28
        assert all(item.watched_seconds == 0.0 for item in report.daily)
    finally:
        database.close()


@pytest.mark.parametrize("month", [0, 13, True, 1.5])
def test_monthly_report_rejects_invalid_month(tmp_path: Path, month: object) -> None:
    database, _movies = _database_with_movies(tmp_path)
    try:
        with pytest.raises(ValueError, match="month"):
            CinemaViewingAnalyticsService(database).monthly_report(2026, month)  # type: ignore[arg-type]
    finally:
        database.close()


def test_monthly_report_rejects_invalid_limit(tmp_path: Path) -> None:
    database, _movies = _database_with_movies(tmp_path)
    try:
        with pytest.raises(ValueError, match="limit"):
            CinemaViewingAnalyticsService(database).monthly_report(2026, 12, limit=0)
    finally:
        database.close()
