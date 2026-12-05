"""Indexed local movie files and user-maintained movie-library state."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from meloreel.database.models.base import Base


class Movie(Base):
    """One playable local movie file in a registered movie library."""

    __tablename__ = "movies"
    __table_args__ = (
        Index("ix_movies_title", "title"),
        Index("ix_movies_location_available", "library_location_id", "is_available"),
        Index("ix_movies_watchlist", "is_watchlisted"),
        CheckConstraint("user_rating IS NULL OR (user_rating >= 0 AND user_rating <= 10)", name="ck_movies_rating_range"),
        CheckConstraint("last_position_seconds >= 0", name="ck_movies_position_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    library_location_id: Mapped[int] = mapped_column(
        ForeignKey("library_locations.id", ondelete="CASCADE"), nullable=False
    )
    path: Mapped[str] = mapped_column(String(4096), unique=True, nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    modified_at_ns: Mapped[int] = mapped_column(Integer, nullable=False)
    metadata_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    metadata_signature: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    title: Mapped[str] = mapped_column(String(1024), nullable=False)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    overview: Mapped[str | None] = mapped_column(Text, nullable=True)
    runtime_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    genres_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    poster_path: Mapped[str | None] = mapped_column(String(4096), nullable=True)

    # Personal state is deliberately separate from scanned metadata.
    user_rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_watchlisted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_watched: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_position_seconds: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    last_watched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC), nullable=False,
    )
