"""Persistent user-curated movie collections."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from meloreel.database.connection import Database
from meloreel.database.models import Movie, MovieCollection, MovieCollectionItem


@dataclass(frozen=True, slots=True)
class MovieCollectionInfo:
    id: int
    name: str
    description: str | None
    movie_count: int
    created_at: datetime
    updated_at: datetime


class MovieCollectionService:
    """Create collections and maintain their ordered movie memberships."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def list_collections(self) -> list[MovieCollectionInfo]:
        with self.database.session() as session:
            rows = session.execute(
                select(MovieCollection, func.count(MovieCollectionItem.id))
                .outerjoin(
                    MovieCollectionItem,
                    MovieCollectionItem.collection_id == MovieCollection.id,
                )
                .group_by(MovieCollection.id)
                .order_by(func.lower(MovieCollection.name), MovieCollection.id)
            ).all()
            return [
                MovieCollectionInfo(
                    id=collection.id,
                    name=collection.name,
                    description=collection.description,
                    movie_count=int(count or 0),
                    created_at=collection.created_at,
                    updated_at=collection.updated_at,
                )
                for collection, count in rows
            ]

    def create_collection(self, name: str, description: str | None = None) -> int:
        clean_name = _normalize_name(name)
        clean_description = _normalize_description(description)
        key = clean_name.casefold()
        try:
            with self.database.session() as session:
                if session.scalar(
                    select(MovieCollection.id).where(MovieCollection.name_key == key)
                ) is not None:
                    raise ValueError(f'A collection named "{clean_name}" already exists.')
                collection = MovieCollection(
                    name=clean_name,
                    name_key=key,
                    description=clean_description,
                )
                session.add(collection)
                session.flush()
                return collection.id
        except IntegrityError as exc:
            raise ValueError(f'A collection named "{clean_name}" already exists.') from exc

    def update_collection(
        self,
        collection_id: int,
        name: str,
        description: str | None = None,
    ) -> None:
        clean_name = _normalize_name(name)
        clean_description = _normalize_description(description)
        key = clean_name.casefold()
        try:
            with self.database.session() as session:
                collection = session.get(MovieCollection, collection_id)
                if collection is None:
                    raise ValueError(f"Movie collection {collection_id} does not exist.")
                duplicate = session.scalar(
                    select(MovieCollection.id).where(
                        MovieCollection.name_key == key,
                        MovieCollection.id != collection_id,
                    )
                )
                if duplicate is not None:
                    raise ValueError(f'A collection named "{clean_name}" already exists.')
                collection.name = clean_name
                collection.name_key = key
                collection.description = clean_description
        except IntegrityError as exc:
            raise ValueError(f'A collection named "{clean_name}" already exists.') from exc

    def delete_collection(self, collection_id: int) -> bool:
        with self.database.session() as session:
            collection = session.get(MovieCollection, collection_id)
            if collection is None:
                return False
            session.delete(collection)
            return True

    def add_movie(self, collection_id: int, movie_id: int) -> bool:
        with self.database.session() as session:
            collection = session.get(MovieCollection, collection_id)
            if collection is None:
                raise ValueError(f"Movie collection {collection_id} does not exist.")
            movie = session.get(Movie, movie_id)
            if movie is None:
                raise ValueError(f"Movie {movie_id} does not exist.")
            if not movie.is_available:
                raise ValueError("An unavailable movie cannot be added to a collection.")
            existing = session.scalar(
                select(MovieCollectionItem.id).where(
                    MovieCollectionItem.collection_id == collection_id,
                    MovieCollectionItem.movie_id == movie_id,
                )
            )
            if existing is not None:
                return False
            last_position = session.scalar(
                select(func.max(MovieCollectionItem.position)).where(
                    MovieCollectionItem.collection_id == collection_id
                )
            )
            session.add(
                MovieCollectionItem(
                    collection_id=collection_id,
                    movie_id=movie_id,
                    position=int(last_position) + 1 if last_position is not None else 0,
                )
            )
            return True

    def remove_movie(self, collection_id: int, movie_id: int) -> bool:
        with self.database.session() as session:
            item = session.scalar(
                select(MovieCollectionItem).where(
                    MovieCollectionItem.collection_id == collection_id,
                    MovieCollectionItem.movie_id == movie_id,
                )
            )
            if item is None:
                return False
            session.delete(item)
            session.flush()
            self._compact_positions(session, collection_id)
            return True

    def move_movie(self, collection_id: int, movie_id: int, direction: int) -> bool:
        if direction not in (-1, 1):
            raise ValueError("Collection movement direction must be -1 or 1.")
        with self.database.session() as session:
            entries = session.scalars(
                select(MovieCollectionItem)
                .where(MovieCollectionItem.collection_id == collection_id)
                .order_by(MovieCollectionItem.position, MovieCollectionItem.id)
            ).all()
            current_index = next(
                (index for index, entry in enumerate(entries) if entry.movie_id == movie_id),
                None,
            )
            if current_index is None:
                return False
            target_index = current_index + direction
            if target_index < 0 or target_index >= len(entries):
                return False
            current = entries[current_index]
            target = entries[target_index]
            current.position, target.position = target.position, current.position
            return True

    def contains_movie(self, collection_id: int, movie_id: int) -> bool:
        with self.database.session() as session:
            return session.scalar(
                select(MovieCollectionItem.id).where(
                    MovieCollectionItem.collection_id == collection_id,
                    MovieCollectionItem.movie_id == movie_id,
                )
            ) is not None

    @staticmethod
    def _compact_positions(session, collection_id: int) -> None:
        entries = session.scalars(
            select(MovieCollectionItem)
            .where(MovieCollectionItem.collection_id == collection_id)
            .order_by(MovieCollectionItem.position, MovieCollectionItem.id)
        ).all()
        for position, entry in enumerate(entries):
            entry.position = position


def _normalize_name(value: str) -> str:
    clean = " ".join(str(value or "").split())
    if not clean:
        raise ValueError("Collection name cannot be empty.")
    if len(clean) > 160:
        raise ValueError("Collection name cannot exceed 160 characters.")
    return clean


def _normalize_description(value: str | None) -> str | None:
    clean = str(value or "").strip()
    return clean or None
