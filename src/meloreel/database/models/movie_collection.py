"""User-curated movie collections and ordered movie membership."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from meloreel.database.models.base import Base


class MovieCollection(Base):
    __tablename__ = "movie_collections"
    __table_args__ = (Index("ix_movie_collections_name", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    name_key: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )
    entries: Mapped[list["MovieCollectionItem"]] = relationship(
        back_populates="collection",
        cascade="all, delete-orphan",
        order_by="MovieCollectionItem.position",
    )


class MovieCollectionItem(Base):
    __tablename__ = "movie_collection_items"
    __table_args__ = (
        UniqueConstraint("collection_id", "movie_id", name="uq_movie_collection_movie"),
        Index("ix_movie_collection_items_order", "collection_id", "position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    collection_id: Mapped[int] = mapped_column(
        ForeignKey("movie_collections.id", ondelete="CASCADE"), nullable=False
    )
    movie_id: Mapped[int] = mapped_column(
        ForeignKey("movies.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )

    collection: Mapped[MovieCollection] = relationship(back_populates="entries")
