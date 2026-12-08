from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from meloreel.dashboard.service import HomeDashboardService
from meloreel.database.connection import Database
from meloreel.database.models import (
    Album,
    Artist,
    LibraryLocation,
    ListeningSession,
    Movie,
    Playlist,
    Track,
)


def make_database(path: Path) -> Database:
    database = Database.from_path(path)
    database.initialize()
    return database


def seed_dashboard_data(database: Database) -> datetime:
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    with database.session() as session:
        music_location = LibraryLocation(path="/media/music", media_type="music")
        movie_location = LibraryLocation(path="/media/movies", media_type="movie")
        artist = Artist(name="Example Artist", name_key="example artist")
        session.add_all([music_location, movie_location, artist])
        session.flush()

        album = Album(
            title="Night Drive",
            identity_key="example artist|night drive",
            artist_id=artist.id,
        )
        session.add(album)
        session.flush()

        session.add_all(
            [
                Track(
                    library_location_id=music_location.id,
                    path="/media/music/older.mp3",
                    file_size=100,
                    modified_at_ns=100,
                    title="Older Track",
                    artist_id=artist.id,
                    album_id=album.id,
                    added_at=now - timedelta(days=3),
                    is_available=True,
                ),
                Track(
                    library_location_id=music_location.id,
                    path="/media/music/newer.mp3",
                    file_size=100,
                    modified_at_ns=200,
                    title="Newer Track",
                    artist_id=artist.id,
                    album_id=album.id,
                    added_at=now - timedelta(days=1),
                    is_available=True,
                ),
                Track(
                    library_location_id=music_location.id,
                    path="/media/music/missing.mp3",
                    file_size=100,
                    modified_at_ns=300,
                    title="Unavailable Track",
                    artist_id=artist.id,
                    album_id=album.id,
                    added_at=now,
                    is_available=False,
                ),
                Movie(
                    library_location_id=movie_location.id,
                    path="/media/movies/older.mkv",
                    file_size=500,
                    modified_at_ns=100,
                    title="Older Movie",
                    year=2020,
                    added_at=now - timedelta(days=4),
                    last_position_seconds=900,
                    runtime_seconds=3600,
                    last_watched_at=now - timedelta(days=3),
                    is_available=True,
                ),
                Movie(
                    library_location_id=movie_location.id,
                    path="/media/movies/newer.mkv",
                    file_size=500,
                    modified_at_ns=200,
                    title="Newer Movie",
                    year=2024,
                    added_at=now - timedelta(days=2),
                    last_position_seconds=600,
                    last_watched_at=now - timedelta(days=1),
                    is_available=True,
                ),
                Movie(
                    library_location_id=movie_location.id,
                    path="/media/movies/missing.mkv",
                    file_size=500,
                    modified_at_ns=300,
                    title="Unavailable Movie",
                    year=2025,
                    added_at=now,
                    last_position_seconds=1200,
                    is_available=False,
                ),
                Playlist(name="Road Trip", name_key="road trip"),
                ListeningSession(
                    track_title="Older Track",
                    artist_name="Example Artist",
                    path_snapshot="/media/music/older.mp3",
                    started_at=now - timedelta(days=1),
                    listened_seconds=45,
                    qualified_play=True,
                ),
                ListeningSession(
                    track_title="Newer Track",
                    artist_name="Example Artist",
                    path_snapshot="/media/music/newer.mp3",
                    started_at=now - timedelta(minutes=5),
                    listened_seconds=18,
                    qualified_play=False,
                ),
                ListeningSession(
                    track_title="Not Actually Played",
                    artist_name="Example Artist",
                    path_snapshot="/media/music/never-played.mp3",
                    started_at=now,
                    listened_seconds=0,
                    qualified_play=False,
                ),
            ]
        )
    return now


def test_dashboard_counts_available_media_and_enabled_folders(tmp_path: Path) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        seed_dashboard_data(database)
        data = HomeDashboardService(database).load()

        assert data.summary.tracks == 2
        assert data.summary.artists == 1
        assert data.summary.albums == 1
        assert data.summary.movies == 2
        assert data.summary.playlists == 1
        assert data.summary.music_folders == 1
        assert data.summary.movie_folders == 1
    finally:
        database.close()


def test_dashboard_recent_lists_are_newest_first_and_limited(tmp_path: Path) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        seed_dashboard_data(database)
        data = HomeDashboardService(database).load(limit=1)

        assert [item.title for item in data.recently_added_tracks] == ["Newer Track"]
        assert [item.title for item in data.recently_added_movies] == ["Newer Movie"]
        assert [item.title for item in data.recent_listening] == ["Newer Track"]
        assert data.recently_added_tracks[0].artist == "Example Artist"
        assert data.recently_added_tracks[0].track_id is not None
        assert data.recently_added_movies[0].movie_id is not None
        assert data.recent_listening[0].listened_seconds == 18
        assert [item.title for item in data.continue_watching] == ["Newer Movie"]
    finally:
        database.close()


def test_unavailable_media_is_not_shown_as_recently_added(tmp_path: Path) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        seed_dashboard_data(database)
        data = HomeDashboardService(database).load()

        assert "Unavailable Track" not in [item.title for item in data.recently_added_tracks]
        assert "Unavailable Movie" not in [item.title for item in data.recently_added_movies]
        assert "Unavailable Movie" not in [item.title for item in data.continue_watching]
    finally:
        database.close()


def test_continue_watching_uses_saved_progress_and_recent_play_order(tmp_path: Path) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        seed_dashboard_data(database)
        data = HomeDashboardService(database).load()

        assert [item.title for item in data.continue_watching] == [
            "Newer Movie",
            "Older Movie",
        ]
        assert data.continue_watching[0].movie_id > 0
        assert data.continue_watching[0].position_seconds == 600
        assert data.continue_watching[0].runtime_seconds is None
        assert data.continue_watching[0].year == 2024
        assert data.continue_watching[1].position_seconds == 900
        assert data.continue_watching[1].runtime_seconds == 3600
    finally:
        database.close()


def test_continue_watching_respects_dashboard_limit(tmp_path: Path) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        seed_dashboard_data(database)
        data = HomeDashboardService(database).load(limit=1)

        assert [item.title for item in data.continue_watching] == ["Newer Movie"]
    finally:
        database.close()


def test_listening_history_survives_unavailable_source_media(tmp_path: Path) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        seed_dashboard_data(database)
        data = HomeDashboardService(database).load()

        assert [item.title for item in data.recent_listening] == [
            "Newer Track",
            "Older Track",
        ]
        assert all(item.listened_seconds > 0 for item in data.recent_listening)
    finally:
        database.close()


def test_recent_listening_marks_only_available_source_tracks_as_playable(
    tmp_path: Path,
) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        now = seed_dashboard_data(database)
        with database.session() as session:
            available_id = session.scalar(
                select(Track.id).where(Track.path == "/media/music/newer.mp3")
            )
            unavailable_id = session.scalar(
                select(Track.id).where(Track.path == "/media/music/missing.mp3")
            )
            session.add_all(
                [
                    ListeningSession(
                        track_id=available_id,
                        track_title="Playable Again",
                        artist_name="Example Artist",
                        path_snapshot="/media/music/newer.mp3",
                        started_at=now + timedelta(minutes=2),
                        listened_seconds=45,
                        qualified_play=True,
                    ),
                    ListeningSession(
                        track_id=unavailable_id,
                        track_title="Archived Listening Snapshot",
                        artist_name="Example Artist",
                        path_snapshot="/media/music/missing.mp3",
                        started_at=now + timedelta(minutes=1),
                        listened_seconds=60,
                        qualified_play=True,
                    ),
                ]
            )

        data = HomeDashboardService(database).load(limit=10)
        by_title = {item.title: item for item in data.recent_listening}

        assert by_title["Playable Again"].track_id == available_id
        assert by_title["Archived Listening Snapshot"].track_id is None
        assert by_title["Archived Listening Snapshot"].listened_seconds == 60
    finally:
        database.close()


def test_dashboard_defaults_to_empty_collection(tmp_path: Path) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        data = HomeDashboardService(database).load()
        assert data.summary.tracks == 0
        assert data.summary.movies == 0
        assert data.recently_added_tracks == ()
        assert data.recently_added_movies == ()
        assert data.recent_listening == ()
        assert data.continue_watching == ()
    finally:
        database.close()


def test_dashboard_rejects_non_positive_limit(tmp_path: Path) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        with pytest.raises(ValueError, match="limit must be at least 1"):
            HomeDashboardService(database).load(limit=0)
    finally:
        database.close()
