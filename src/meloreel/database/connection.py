"""SQLite engine and session management."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker

from meloreel.database.models import Base


class Database:
    """Owns the SQLAlchemy engine and session factory."""

    def __init__(self, database_url: str, *, echo: bool = False) -> None:
        connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine: Engine = create_engine(
            database_url,
            echo=echo,
            future=True,
            connect_args=connect_args,
        )

        if database_url.startswith("sqlite"):
            self._configure_sqlite(self.engine)

        self._session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    @classmethod
    def from_path(cls, database_path: Path, *, echo: bool = False) -> "Database":
        """Create a database manager for a SQLite file path."""

        database_path = database_path.expanduser().resolve()
        database_path.parent.mkdir(parents=True, exist_ok=True)
        return cls(f"sqlite:///{database_path.as_posix()}", echo=echo)

    @staticmethod
    def _configure_sqlite(engine: Engine) -> None:
        """Enable SQLite foreign-key enforcement and WAL journaling."""

        @event.listens_for(engine, "connect")
        def set_sqlite_pragmas(dbapi_connection: object, _connection_record: object) -> None:
            cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
            try:
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()

    def initialize(self) -> None:
        """Create any tables not yet present in the local database."""

        Base.metadata.create_all(self.engine)
        self._upgrade_local_schema()

    def _upgrade_local_schema(self) -> None:
        """Apply small, idempotent SQLite upgrades for existing local databases."""

        inspector = inspect(self.engine)
        if "tracks" not in inspector.get_table_names():
            return
        track_columns = {column["name"] for column in inspector.get_columns("tracks")}
        track_upgrades = {
            "metadata_version": "INTEGER NOT NULL DEFAULT 0",
            "genre_classification_status": "VARCHAR(24)",
            "genre_model_id": "VARCHAR(200)",
            "genre_classified_at": "DATETIME",
            "genre_classification_error": "TEXT",
        }
        with self.engine.begin() as connection:
            for column_name, column_type in track_upgrades.items():
                if column_name not in track_columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE tracks ADD COLUMN {column_name} {column_type}"
                    )

        if "track_genres" in inspector.get_table_names():
            genre_columns = {
                column["name"] for column in inspector.get_columns("track_genres")
            }
            with self.engine.begin() as connection:
                if "model_id" not in genre_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE track_genres ADD COLUMN model_id VARCHAR(200)"
                    )
                if "classified_at" not in genre_columns:
                    connection.exec_driver_sql(
                        "ALTER TABLE track_genres ADD COLUMN classified_at DATETIME"
                    )

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Provide a transactional session that commits or rolls back safely."""

        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def close(self) -> None:
        """Dispose of the connection pool."""

        self.engine.dispose()
