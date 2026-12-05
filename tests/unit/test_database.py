from pathlib import Path

from sqlalchemy import inspect, select

from meloreel.database.connection import Database
from meloreel.database.models import AppSetting, Base, LibraryLocation


def test_initialize_creates_foundation_tables(tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    try:
        database.initialize()
        table_names = set(inspect(database.engine).get_table_names())

        assert "app_settings" in table_names
        assert "library_locations" in table_names
        assert "playlists" in table_names
        assert "playlist_tracks" in table_names
        assert "movies" in table_names
        assert "movie_watch_sessions" in table_names
    finally:
        database.close()


def test_database_session_commits_changes(tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    try:
        database.initialize()

        with database.session() as session:
            session.add(AppSetting(key="theme", value="dark"))

        with database.session() as session:
            setting = session.scalar(select(AppSetting).where(AppSetting.key == "theme"))

        assert setting is not None
        assert setting.value == "dark"
    finally:
        database.close()


def test_library_location_can_be_saved(tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    try:
        database.initialize()
        with database.session() as session:
            location = LibraryLocation(path="D:/Media/Music", media_type="music")
            session.add(location)
            session.flush()
            location_id = location.id

        with database.session() as session:
            saved_location = session.get(LibraryLocation, location_id)

        assert saved_location is not None
        assert saved_location.path == "D:/Media/Music"
        assert saved_location.media_type == "music"
        assert saved_location.is_enabled is True
    finally:
        database.close()


def test_existing_database_schema_gains_metadata_version_column(tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    try:
        # Build a pre-Alembic database with the legacy schema shape.
        Base.metadata.create_all(database.engine)
        with database.engine.begin() as connection:
            connection.exec_driver_sql("ALTER TABLE tracks DROP COLUMN metadata_version")

        database.initialize()
        columns = {column["name"] for column in inspect(database.engine).get_columns("tracks")}

        assert "metadata_version" in columns
    finally:
        database.close()


def test_initialize_creates_listening_analytics_table(tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    try:
        database.initialize()
        table_names = set(inspect(database.engine).get_table_names())
        assert "listening_sessions" in table_names
    finally:
        database.close()


def test_initialize_adds_genre_classification_columns_to_existing_database(tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    try:
        # Simulate a legacy database before Alembic has stamped the baseline.
        Base.metadata.create_all(database.engine)
        with database.engine.begin() as connection:
            for column in (
                "genre_classification_status", "genre_model_id",
                "genre_classified_at", "genre_classification_error",
            ):
                connection.exec_driver_sql(f"ALTER TABLE tracks DROP COLUMN {column}")
            connection.exec_driver_sql("ALTER TABLE track_genres DROP COLUMN model_id")
            connection.exec_driver_sql("ALTER TABLE track_genres DROP COLUMN classified_at")

        database.initialize()
        track_columns = {column["name"] for column in inspect(database.engine).get_columns("tracks")}
        link_columns = {column["name"] for column in inspect(database.engine).get_columns("track_genres")}
        assert {"genre_classification_status", "genre_model_id", "genre_classified_at", "genre_classification_error"} <= track_columns
        assert {"model_id", "classified_at"} <= link_columns
    finally:
        database.close()
