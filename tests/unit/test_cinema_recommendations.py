import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from meloreel.cinema.library import MovieLibraryService
from meloreel.cinema.recommendations import MovieRecommendationService
from meloreel.database.connection import Database
from meloreel.database.models import Movie, MovieWatchSession


def _make_library(tmp_path: Path, filenames: tuple[str, ...]):
    root = tmp_path / "Movies"
    root.mkdir()
    for filename in filenames:
        (root / filename).write_bytes(filename.encode("utf-8"))
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    library = MovieLibraryService(database, tmp_path / "artwork")
    location_id = library.add_location(root)
    library.scan_location(location_id)
    return database, library, location_id


def _set_genres(database: Database, values: dict[str, tuple[str, ...]]) -> dict[str, int]:
    with database.session() as session:
        movies = {
            movie.title: movie
            for movie in session.scalars(select(Movie)).all()
        }
        for title, genres in values.items():
            movies[title].genres_json = json.dumps(list(genres))
        return {title: movie.id for title, movie in movies.items()}


def test_recommendations_follow_positive_and_negative_ratings_and_exclude_seen_movies(
    tmp_path: Path,
) -> None:
    database, library, location_id = _make_library(
        tmp_path,
        (
            "Favourite Drama (2020).mp4",
            "Low Rated Horror (2019).mp4",
            "Drama Discovery (2024).mkv",
            "Mixed Drama Horror (2023).mkv",
            "Horror Discovery (2022).mp4",
            "Watchlist Science Fiction (2021).mp4",
            "Already Watched Drama (2018).mp4",
            "In Progress Drama (2025).mp4",
            "Unavailable Drama (2017).mp4",
        ),
    )
    try:
        ids = _set_genres(
            database,
            {
                "Favourite Drama": ("Drama",),
                "Low Rated Horror": ("Horror",),
                "Drama Discovery": ("Drama",),
                "Mixed Drama Horror": ("Drama", "Horror"),
                "Horror Discovery": ("Horror",),
                "Watchlist Science Fiction": ("Science Fiction",),
                "Already Watched Drama": ("Drama",),
                "In Progress Drama": ("Drama",),
                "Unavailable Drama": ("Drama",),
            },
        )
        library.set_rating(ids["Favourite Drama"], 9.5)
        library.mark_watched(ids["Favourite Drama"], True)
        library.set_rating(ids["Low Rated Horror"], 1.0)
        library.mark_watched(ids["Already Watched Drama"], True)
        library.set_watchlisted(ids["Watchlist Science Fiction"], True)

        with database.session() as session:
            session.get(Movie, ids["In Progress Drama"]).last_position_seconds = 420.0

        unavailable_path = tmp_path / "Movies" / "Unavailable Drama (2017).mp4"
        unavailable_path.unlink()
        library.scan_location(location_id)

        service = MovieRecommendationService(database)
        results = service.recommend(location_id=location_id, limit=20)
        titles = [item.title for item in results]

        assert titles[0] == "Drama Discovery"
        assert "Mixed Drama Horror" in titles
        assert "Watchlist Science Fiction" in titles
        assert "Horror Discovery" not in titles
        assert "Already Watched Drama" not in titles
        assert "In Progress Drama" not in titles
        assert "Unavailable Drama" not in titles
        assert next(item for item in results if item.title == "Drama Discovery").reason == (
            "Matches your interest in Drama"
        )
        watchlist_pick = next(
            item for item in results if item.title == "Watchlist Science Fiction"
        )
        assert watchlist_pick.reason == "Already on your watchlist"
        assert service.recommend(location_id=location_id, limit=20) == results
    finally:
        database.close()


def test_watch_sessions_alone_create_genre_affinity(tmp_path: Path) -> None:
    database, _library, location_id = _make_library(
        tmp_path,
        (
            "Viewed Mystery (2020).mp4",
            "Mystery Recommendation (2024).mp4",
            "Unrelated Comedy (2023).mp4",
        ),
    )
    try:
        ids = _set_genres(
            database,
            {
                "Viewed Mystery": ("Mystery",),
                "Mystery Recommendation": ("Mystery",),
                "Unrelated Comedy": ("Comedy",),
            },
        )
        with database.session() as session:
            session.add(
                MovieWatchSession(
                    movie_id=ids["Viewed Mystery"],
                    started_at=datetime(2026, 1, 1, tzinfo=UTC),
                    ended_at=datetime(2026, 1, 1, 1, tzinfo=UTC),
                    watched_seconds=2400.0,
                )
            )

        results = MovieRecommendationService(database).recommend(
            location_id=location_id
        )
        assert [item.title for item in results] == ["Mystery Recommendation"]
        assert results[0].reason == "Matches your interest in Mystery"
    finally:
        database.close()


def test_without_a_preference_profile_only_watchlist_movies_are_suggested(
    tmp_path: Path,
) -> None:
    database, library, location_id = _make_library(
        tmp_path,
        ("Watchlist Pick (2024).mp4", "Unlisted Pick (2023).mp4"),
    )
    try:
        ids = _set_genres(
            database,
            {
                "Watchlist Pick": ("Adventure",),
                "Unlisted Pick": ("Adventure",),
            },
        )
        library.set_watchlisted(ids["Watchlist Pick"], True)

        results = MovieRecommendationService(database).recommend(
            location_id=location_id
        )
        assert [item.title for item in results] == ["Watchlist Pick"]
        assert results[0].reason == "Already on your watchlist"
    finally:
        database.close()


def test_recommendation_limit_is_bounded_and_nonempty(tmp_path: Path) -> None:
    database, library, location_id = _make_library(
        tmp_path,
        (
            "Favourite Comedy (2020).mp4",
            "Comedy One (2021).mp4",
            "Comedy Two (2022).mp4",
        ),
    )
    try:
        ids = _set_genres(
            database,
            {
                "Favourite Comedy": ("Comedy",),
                "Comedy One": ("Comedy",),
                "Comedy Two": ("Comedy",),
            },
        )
        library.mark_watched(ids["Favourite Comedy"], True)
        service = MovieRecommendationService(database)

        assert [item.title for item in service.recommend(
            location_id=location_id, limit=1
        )] == ["Comedy One"]
        assert service.recommend(location_id=location_id, limit=0) == [
            service.recommend(location_id=location_id, limit=1)[0]
        ]
        assert service.recommend(location_id=location_id, limit=500) == (
            service.recommend(location_id=location_id, limit=50)
        )
    finally:
        database.close()
