"""Indexed audio files and their extracted metadata."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meloreel.database.models.base import Base


class Track(Base):
    __tablename__ = "tracks"
    __table_args__ = (
        Index("ix_tracks_title", "title"),
        Index("ix_tracks_artist_id", "artist_id"),
        Index("ix_tracks_album_id", "album_id"),
        Index("ix_tracks_location_available", "library_location_id", "is_available"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    library_location_id: Mapped[int] = mapped_column(
        ForeignKey("library_locations.id", ondelete="CASCADE"), nullable=False
    )
    path: Mapped[str] = mapped_column(String(4096), unique=True, nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    modified_at_ns: Mapped[int] = mapped_column(Integer, nullable=False)
    metadata_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    title: Mapped[str] = mapped_column(String(1024), nullable=False)
    artist_id: Mapped[int | None] = mapped_column(ForeignKey("artists.id"), nullable=True)
    album_id: Mapped[int | None] = mapped_column(ForeignKey("albums.id"), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    track_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    disc_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    release_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bitrate_kbps: Mapped[float | None] = mapped_column(Float, nullable=True)
    sample_rate_hz: Mapped[int | None] = mapped_column(Integer, nullable=True)
    channels: Mapped[int | None] = mapped_column(Integer, nullable=True)
    codec: Mapped[str | None] = mapped_column(String(80), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(160), nullable=True)
    is_lossless: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    artwork_path: Mapped[str | None] = mapped_column(String(4096), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    genre_classification_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    genre_model_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    genre_classified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    genre_classification_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC), nullable=False,
    )

    artist: Mapped["Artist | None"] = relationship()
    album: Mapped["Album | None"] = relationship()
    track_genres: Mapped[list["TrackGenre"]] = relationship(
        back_populates="track", cascade="all, delete-orphan", lazy="selectin"
    )
