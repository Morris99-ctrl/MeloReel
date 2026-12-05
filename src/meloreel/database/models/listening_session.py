"""Durable snapshots of individual listening sessions."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from meloreel.database.models.base import Base


class ListeningSession(Base):
    """One continuous play/pause/resume session for a track.

    Descriptive fields are snapshots so historical reports remain meaningful if
    library metadata is later corrected or a track becomes unavailable.
    """

    __tablename__ = "listening_sessions"
    __table_args__ = (
        Index("ix_listening_sessions_started_at", "started_at"),
        Index("ix_listening_sessions_track_id", "track_id"),
        Index("ix_listening_sessions_qualified", "qualified_play"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    track_id: Mapped[int | None] = mapped_column(
        ForeignKey("tracks.id", ondelete="SET NULL"), nullable=True
    )
    track_title: Mapped[str] = mapped_column(String(1024), nullable=False)
    artist_name: Mapped[str | None] = mapped_column(String(512), nullable=True)
    album_title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    genres_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    path_snapshot: Mapped[str] = mapped_column(String(4096), nullable=False)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    listened_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    last_position_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    qualified_play: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
