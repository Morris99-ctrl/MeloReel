"""Durable movie viewing history, watch progress and crash recovery."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select

from meloreel.database.connection import Database
from meloreel.database.models import Movie, MovieWatchSession


@dataclass(frozen=True, slots=True)
class WatchHistoryItem:
    session_id: int
    movie_id: int
    title: str
    started_at: datetime
    ended_at: datetime | None
    watched_seconds: float
    completed: bool


class MovieWatchService:
    """Persist viewing sessions and resume positions in short transactions."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def recover_interrupted_sessions(self) -> int:
        """Close sessions left open by a crash, keeping their last checkpoint."""
        recovered = 0
        now = datetime.now(UTC)
        with self.database.session() as session:
            open_sessions = session.scalars(
                select(MovieWatchSession).where(MovieWatchSession.ended_at.is_(None))
            ).all()
            for watch_session in open_sessions:
                watch_session.ended_at = now
                movie = session.get(Movie, watch_session.movie_id)
                if movie is not None:
                    movie.last_position_seconds = max(
                        0.0, float(watch_session.position_end_seconds or 0.0)
                    )
                recovered += 1
        return recovered

    def begin(self, movie_id: int, position_seconds: float = 0.0) -> int:
        position = max(0.0, float(position_seconds))
        with self.database.session() as session:
            movie = session.get(Movie, movie_id)
            if movie is None:
                raise ValueError(f"Movie {movie_id} does not exist.")
            if not movie.is_available:
                raise ValueError("This movie file is currently unavailable.")
            watch_session = MovieWatchSession(
                movie_id=movie_id,
                position_start_seconds=position,
                position_end_seconds=position,
            )
            session.add(watch_session)
            movie.last_position_seconds = position
            session.flush()
            return watch_session.id

    def checkpoint(
        self,
        session_id: int,
        position_seconds: float,
        watched_delta_seconds: float,
    ) -> None:
        position = max(0.0, float(position_seconds))
        delta = max(0.0, min(float(watched_delta_seconds), 10.0))
        with self.database.session() as session:
            watch_session = session.get(MovieWatchSession, session_id)
            if watch_session is None or watch_session.ended_at is not None:
                return
            watch_session.position_end_seconds = position
            watch_session.watched_seconds = max(0.0, watch_session.watched_seconds + delta)
            movie = session.get(Movie, watch_session.movie_id)
            if movie is not None:
                movie.last_position_seconds = position

    def finish(
        self,
        session_id: int,
        position_seconds: float,
        *,
        completed: bool = False,
        duration_seconds: float | None = None,
    ) -> bool:
        position = max(0.0, float(position_seconds))
        now = datetime.now(UTC)
        with self.database.session() as session:
            watch_session = session.get(MovieWatchSession, session_id)
            if watch_session is None or watch_session.ended_at is not None:
                return False
            movie = session.get(Movie, watch_session.movie_id)
            if movie is None:
                watch_session.ended_at = now
                return False
            reached_end = (
                duration_seconds is not None
                and duration_seconds > 0
                and position >= max(0.0, float(duration_seconds) - 2.5)
            )
            is_complete = bool(completed or reached_end)
            watch_session.position_end_seconds = position
            watch_session.completed = is_complete
            watch_session.ended_at = now
            movie.last_watched_at = now
            if is_complete:
                movie.is_watched = True
                movie.last_position_seconds = 0.0
            else:
                movie.last_position_seconds = position
            return True

    def update_runtime(self, movie_id: int, duration_seconds: float) -> None:
        """Persist a reliable player-reported duration when available."""
        duration = float(duration_seconds)
        if duration <= 0:
            return
        with self.database.session() as session:
            movie = session.get(Movie, movie_id)
            if movie is not None and (
                movie.runtime_seconds is None
                or abs(float(movie.runtime_seconds) - duration) > 1.0
            ):
                movie.runtime_seconds = duration

    def list_history(self, limit: int = 50) -> list[WatchHistoryItem]:
        safe_limit = max(1, min(int(limit), 500))
        with self.database.session() as session:
            rows = session.execute(
                select(MovieWatchSession, Movie.title)
                .join(Movie, Movie.id == MovieWatchSession.movie_id)
                .order_by(MovieWatchSession.started_at.desc(), MovieWatchSession.id.desc())
                .limit(safe_limit)
            ).all()
            return [
                WatchHistoryItem(
                    session_id=watch_session.id,
                    movie_id=watch_session.movie_id,
                    title=title,
                    started_at=watch_session.started_at,
                    ended_at=watch_session.ended_at,
                    watched_seconds=watch_session.watched_seconds,
                    completed=watch_session.completed,
                )
                for watch_session, title in rows
            ]
