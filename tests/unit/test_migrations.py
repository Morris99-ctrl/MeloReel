from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select

from meloreel.database.connection import Database
from meloreel.database.models import (
    AppSetting,
    Artist,
    Base,
    LibraryLocation,
    Movie,
    MovieWatchSession,
    Playlist,
    PlaylistTrack,
    SmartPlaylist,
    Track,
)


def _current_revision(database: Database) -> str | None:
    with database.engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def test_fresh_database_is_created_from_the_alembic_baseline(tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "fresh.db")
    try:
        database.initialize()

        tables = set(inspect(database.engine).get_table_names())
        assert set(Base.metadata.tables) <= tables
        assert _current_revision(database) == "0003_movie_collections"
        with database.engine.connect() as connection:
            differences = compare_metadata(
                MigrationContext.configure(connection),
                Base.metadata,
            )
        assert differences == []
        assert "smart_playlists" in tables
        assert "movie_collections" in tables
        assert "movie_collection_items" in tables

        # Startup is idempotent after the database has entered Alembic management.
        database.initialize()
        assert _current_revision(database) == "0003_movie_collections"
    finally:
        database.close()


def test_legacy_database_is_backed_up_and_adopted_without_losing_user_data(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "legacy.db"
    database = Database.from_path(database_path)
    try:
        # Simulate a v0.6 installation: ORM tables exist, but Alembic has not
        # yet recorded a revision.
        Base.metadata.create_all(database.engine)
        with database.session() as session:
            session.add(AppSetting(key="theme", value="dark"))
            location = LibraryLocation(
                path=str(tmp_path / "media"),
                media_type="music",
            )
            session.add(location)
            session.flush()

            artist = Artist(name="Example Artist", name_key="example artist")
            session.add(artist)
            session.flush()

            track = Track(
                library_location_id=location.id,
                path=str(tmp_path / "media" / "song.mp3"),
                file_size=1234,
                modified_at_ns=5678,
                title="Example Song",
                artist_id=artist.id,
            )
            session.add(track)
            session.flush()

            playlist = Playlist(name="Favourites", name_key="favourites")
            session.add(playlist)
            session.flush()
            session.add(
                PlaylistTrack(
                    playlist_id=playlist.id,
                    track_id=track.id,
                    position=0,
                )
            )

            movie_location = LibraryLocation(
                path=str(tmp_path / "movies"),
                media_type="movie",
            )
            session.add(movie_location)
            session.flush()
            movie = Movie(
                library_location_id=movie_location.id,
                path=str(tmp_path / "movies" / "Example.mkv"),
                file_size=999,
                modified_at_ns=111,
                title="Example Movie",
                user_rating=8.5,
                is_watchlisted=True,
            )
            session.add(movie)
            session.flush()
            session.add(
                MovieWatchSession(
                    movie_id=movie.id,
                    position_start_seconds=0.0,
                    position_end_seconds=120.0,
                    watched_seconds=120.0,
                )
            )

        database.initialize()

        assert _current_revision(database) == "0003_movie_collections"
        backup_files = list((tmp_path / "backups").glob("meloreel-before-alembic-*.sqlite3"))
        assert len(backup_files) == 1

        with database.session() as session:
            setting = session.get(AppSetting, "theme")
            saved_track = session.scalar(
                select(Track).where(Track.title == "Example Song")
            )
            saved_playlist = session.scalar(
                select(Playlist).where(Playlist.name == "Favourites")
            )
            saved_movie = session.scalar(
                select(Movie).where(Movie.title == "Example Movie")
            )

            assert setting is not None and setting.value == "dark"
            assert saved_track is not None
            assert saved_playlist is not None
            assert saved_movie is not None
            assert saved_movie.user_rating == 8.5
            assert saved_movie.is_watchlisted is True
            saved_watch_session = session.scalar(
                select(MovieWatchSession).where(
                    MovieWatchSession.movie_id == saved_movie.id
                )
            )
            assert saved_watch_session is not None
    finally:
        database.close()

    # The backup is a standalone, readable SQLite database containing the
    # same user data as the live database.
    backup_path = backup_files[0]
    with sqlite3.connect(backup_path) as backup:
        result = backup.execute("PRAGMA quick_check").fetchone()
        saved_setting = backup.execute(
            "SELECT value FROM app_settings WHERE key = ?", ("theme",)
        ).fetchone()
    assert result == ("ok",)
    assert saved_setting == ("dark",)


def test_legacy_database_with_unrecognised_schema_drift_is_not_stamped(
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "incomplete.db")
    try:
        Base.metadata.create_all(database.engine)
        with database.engine.begin() as connection:
            connection.exec_driver_sql(
                "ALTER TABLE tracks DROP COLUMN duration_seconds"
            )

        with pytest.raises(RuntimeError, match="could not be safely adopted"):
            database.initialize()

        assert _current_revision(database) is None
        backup_files = list((tmp_path / "backups").glob("meloreel-before-alembic-*.sqlite3"))
        assert len(backup_files) == 1
        with sqlite3.connect(backup_files[0]) as backup:
            columns = {
                row[1] for row in backup.execute("PRAGMA table_info(tracks)").fetchall()
            }
        # The backup must reflect the database exactly as it existed before
        # adoption was attempted, including the unrecognised missing column.
        assert "duration_seconds" not in columns
    finally:
        database.close()


def test_sqlite_backup_is_checked_and_does_not_overwrite_live_database(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "source.db"
    database = Database.from_path(database_path)
    try:
        database.initialize()
        with database.session() as session:
            session.add(AppSetting(key="backup_check", value="preserved"))

        backup_path = database.backup_to(tmp_path / "manual-backup.sqlite3")
        with sqlite3.connect(backup_path) as backup:
            assert backup.execute("PRAGMA quick_check").fetchone() == ("ok",)
            assert backup.execute(
                "SELECT value FROM app_settings WHERE key = ?",
                ("backup_check",),
            ).fetchone() == ("preserved",)

        with pytest.raises(ValueError, match="cannot overwrite"):
            database.backup_to(database_path)
    finally:
        database.close()


def test_existing_baseline_database_upgrades_to_movie_collections(
    tmp_path: Path,
) -> None:
    from alembic import command

    database = Database.from_path(tmp_path / "baseline.db")
    try:
        command.upgrade(database._alembic_config(), "0001_initial_schema")
        assert _current_revision(database) == "0001_initial_schema"
        assert "smart_playlists" not in inspect(database.engine).get_table_names()

        database.initialize()

        assert _current_revision(database) == "0003_movie_collections"
        tables = set(inspect(database.engine).get_table_names())
        assert "smart_playlists" in tables
        assert "movie_collections" in tables
        assert "movie_collection_items" in tables
        with database.session() as session:
            assert session.query(SmartPlaylist).count() == 0
    finally:
        database.close()


def test_existing_smart_playlist_database_upgrades_movie_collections(
    tmp_path: Path,
) -> None:
    from alembic import command

    database = Database.from_path(tmp_path / "smart-playlists.db")
    try:
        command.upgrade(database._alembic_config(), "0002_smart_playlists")
        assert _current_revision(database) == "0002_smart_playlists"
        tables = set(inspect(database.engine).get_table_names())
        assert "movie_collections" not in tables
        assert "movie_collection_items" not in tables

        database.initialize()

        assert _current_revision(database) == "0003_movie_collections"
        tables = set(inspect(database.engine).get_table_names())
        assert "movie_collections" in tables
        assert "movie_collection_items" in tables
    finally:
        database.close()
