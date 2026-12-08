from pathlib import Path

import pytest
from sqlalchemy import func, select

from meloreel.cinema.collections import MovieCollectionService
from meloreel.cinema.library import MovieLibraryService
from meloreel.database.connection import Database
from meloreel.database.models import MovieCollection, MovieCollectionItem


def _make_movies(tmp_path: Path) -> tuple[Database, MovieLibraryService, MovieCollectionService, int, dict[str, int]]:
    root = tmp_path / "Movies"
    root.mkdir()
    for filename in ("Alpha (2020).mp4", "Bravo (2021).mkv", "Charlie (2022).mp4"):
        (root / filename).write_bytes(filename.encode("utf-8"))
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    library = MovieLibraryService(database, tmp_path / "artwork")
    collection_service = MovieCollectionService(database)
    location_id = library.add_location(root)
    library.scan_location(location_id)
    movies = {item.title: item.id for item in library.list_movies(location_id=location_id)}
    return database, library, collection_service, location_id, movies


def test_collection_names_are_normalized_unique_and_editable(tmp_path: Path) -> None:
    database, _library, service, _location_id, _movies = _make_movies(tmp_path)
    try:
        collection_id = service.create_collection("  Weekend   Picks  ", "  Films for Friday  ")
        collection = service.list_collections()[0]
        assert collection.id == collection_id
        assert collection.name == "Weekend Picks"
        assert collection.description == "Films for Friday"
        assert collection.movie_count == 0

        with pytest.raises(ValueError, match="already exists"):
            service.create_collection("weekend picks")

        service.update_collection(collection_id, "Family Night", "  A family movie list  ")
        updated = service.list_collections()[0]
        assert updated.name == "Family Night"
        assert updated.description == "A family movie list"

        with pytest.raises(ValueError, match="already exists"):
            service.create_collection("FAMILY NIGHT")
        with pytest.raises(ValueError, match="cannot be empty"):
            service.create_collection("   ")
        with pytest.raises(ValueError, match="160 characters"):
            service.create_collection("x" * 161)
        with pytest.raises(ValueError, match="does not exist"):
            service.update_collection(999, "Missing")
    finally:
        database.close()


def test_collection_membership_search_order_remove_and_delete(tmp_path: Path) -> None:
    database, library, service, location_id, movies = _make_movies(tmp_path)
    try:
        collection_id = service.create_collection("Road Trip")
        alpha, bravo, charlie = movies["Alpha"], movies["Bravo"], movies["Charlie"]

        assert service.add_movie(collection_id, alpha) is True
        assert service.add_movie(collection_id, bravo) is True
        assert service.add_movie(collection_id, charlie) is True
        assert service.add_movie(collection_id, bravo) is False
        assert service.contains_movie(collection_id, bravo)

        assert service.move_movie(collection_id, charlie, -1) is True
        assert service.move_movie(collection_id, alpha, 1) is True
        assert service.move_movie(collection_id, charlie, -1) is False
        with pytest.raises(ValueError, match="-1 or 1"):
            service.move_movie(collection_id, alpha, 0)

        ordered = library.list_movies(
            location_id=location_id,
            collection_id=collection_id,
            sort_by="collection_order",
        )
        assert [movie.title for movie in ordered] == ["Charlie", "Alpha", "Bravo"]

        searched = library.list_movies(
            collection_id=collection_id,
            search="rav",
            sort_by="collection_order",
        )
        assert [movie.title for movie in searched] == ["Bravo"]
        assert library.list_movies(collection_id=999) == []

        assert service.remove_movie(collection_id, alpha) is True
        assert service.remove_movie(collection_id, alpha) is False
        remaining = library.list_movies(
            collection_id=collection_id,
            sort_by="collection_order",
        )
        assert [movie.title for movie in remaining] == ["Charlie", "Bravo"]
        with database.session() as session:
            positions = session.scalars(
                select(MovieCollectionItem.position)
                .where(MovieCollectionItem.collection_id == collection_id)
                .order_by(MovieCollectionItem.position)
            ).all()
        assert positions == [0, 1]

        assert service.delete_collection(collection_id) is True
        assert service.delete_collection(collection_id) is False
        with database.session() as session:
            assert session.scalar(
                select(func.count(MovieCollectionItem.id)).where(
                    MovieCollectionItem.collection_id == collection_id
                )
            ) == 0
            assert session.get(MovieCollection, collection_id) is None
    finally:
        database.close()


def test_collection_membership_survives_movie_unavailability_and_rescan(tmp_path: Path) -> None:
    database, library, service, location_id, movies = _make_movies(tmp_path)
    try:
        collection_id = service.create_collection("Keepers")
        movie_id = movies["Alpha"]
        service.add_movie(collection_id, movie_id)
        movie_path = tmp_path / "Movies" / "Alpha (2020).mp4"
        movie_path.unlink()
        library.scan_location(location_id)

        assert library.list_movies(collection_id=collection_id) == []
        assert service.list_collections()[0].movie_count == 1
        with pytest.raises(ValueError, match="unavailable"):
            service.add_movie(collection_id, movie_id)

        movie_path.write_bytes(b"restored movie")
        library.scan_location(location_id)
        assert [movie.title for movie in library.list_movies(
            collection_id=collection_id
        )] == ["Alpha"]
    finally:
        database.close()



def test_collection_statistics_and_sorting_use_saved_membership_and_watch_data(
    tmp_path: Path,
) -> None:
    from datetime import datetime

    from sqlalchemy import select

    from meloreel.database.models import Movie, MovieWatchSession

    database, _library, service, _location_id, movies = _make_movies(tmp_path)
    try:
        weekend_id = service.create_collection("Weekend Picks")
        classics_id = service.create_collection("Classics")
        service.add_movie(weekend_id, movies["Alpha"])
        service.add_movie(weekend_id, movies["Bravo"])
        service.add_movie(classics_id, movies["Charlie"])

        with database.session() as session:
            alpha = session.get(Movie, movies["Alpha"])
            bravo = session.get(Movie, movies["Bravo"])
            charlie = session.get(Movie, movies["Charlie"])
            assert alpha is not None and bravo is not None and charlie is not None
            alpha.is_watched = True
            bravo.last_position_seconds = 900.0
            charlie.is_watched = True
            session.add_all(
                [
                    MovieWatchSession(movie_id=alpha.id, watched_seconds=3600.0),
                    MovieWatchSession(movie_id=bravo.id, watched_seconds=900.0),
                    MovieWatchSession(movie_id=charlie.id, watched_seconds=1800.0),
                ]
            )
            memberships = session.scalars(select(MovieCollectionItem)).all()
            dates = {
                movies["Alpha"]: datetime(2026, 1, 1),
                movies["Bravo"]: datetime(2026, 1, 2),
                movies["Charlie"]: datetime(2026, 1, 3),
            }
            for membership in memberships:
                membership.added_at = dates[membership.movie_id]

        info = {item.id: item for item in service.list_collections()}
        weekend = info[weekend_id]
        assert weekend.movie_count == 2
        assert weekend.available_count == 2
        assert weekend.watched_count == 1
        assert weekend.in_progress_count == 1
        assert weekend.not_started_count == 0
        assert weekend.completion_percent == 50.0
        assert weekend.session_count == 2
        assert weekend.total_watched_seconds == 4500.0
        assert weekend.last_added_at == datetime(2026, 1, 2)

        classics = info[classics_id]
        assert classics.movie_count == 1
        assert classics.available_count == 1
        assert classics.watched_count == 1
        assert classics.in_progress_count == 0
        assert classics.completion_percent == 100.0
        assert classics.session_count == 1
        assert classics.total_watched_seconds == 1800.0

        assert [
            item.name for item in service.list_collections(sort_by="largest")
        ] == ["Weekend Picks", "Classics"]
        assert [
            item.name for item in service.list_collections(sort_by="most_watched")
        ] == ["Weekend Picks", "Classics"]
        assert [
            item.name for item in service.list_collections(sort_by="completion")
        ] == ["Classics", "Weekend Picks"]
        assert [
            item.name for item in service.list_collections(sort_by="recently_added")
        ] == ["Classics", "Weekend Picks"]
        with pytest.raises(ValueError, match="Unsupported collection sort"):
            service.list_collections(sort_by="unknown")
    finally:
        database.close()
