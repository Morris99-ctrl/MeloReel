"""Durable movie-viewing sessions and resume checkpoints."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from meloreel.database.models.base import Base


class MovieWatchSession(Base):
    __tablename__ = "movie_watch_sessions"
    __table_args__ = (
        Index("ix_movie_watch_sessions_movie_started", "movie_id", "started_at"),
        Index("ix_movie_watch_sessions_started", "started_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    movie_id: Mapped[int] = mapped_column(
        ForeignKey("movies.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    position_start_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    position_end_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    watched_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
