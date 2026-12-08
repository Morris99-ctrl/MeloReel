"""Persistent user-curated movie collections and collection intelligence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, case, func, select
from sqlalchemy.exc import IntegrityError

from meloreel.database.connection import Database
from meloreel.database.models import (
    Movie,
    MovieCollection,
    MovieCollectionItem,
    MovieWatchSession,
)


@dataclass(frozen=True, slots=True)
class MovieCollectionInfo:
    id: int
    name: str
    description: str | None
    movie_count: int
    available_count: int
    watched_count: int
    in_progress_count: int
    session_count: int
    total_watched_seconds: float
    completion_percent: float
    last_added_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @property
    def not_started_count(self) -> int:
        return max(self.available_count - self.watched_count - self.in_progress_count, 0)


class MovieCollectionService:
    """Create collections, maintain membership and summarize collection progress."""

    SORT_MODES = {"name", "recently_added", "largest", "most_watched", "completion"}

    def __init__(self, database: Database) -> None:
        self.database = database

    def list_collections(self, *, sort_by: str = "name") -> list[MovieCollectionInfo]:
        if sort_by not in self.SORT_MODES:
            raise ValueError(f"Unsupported collection sort mode: {sort_by}")

        with self.database.session() as session:
            watch_totals = (
                select(
                    MovieWatchSession.movie_id.label("movie_id"),
                    func.count(MovieWatchSession.id).label("session_count"),
                    func.coalesce(
                        func.sum(MovieWatchSession.watched_seconds), 0.0
                    ).label("total_watched_seconds"),
                )
                .group_by(MovieWatchSession.movie_id)
                .subquery()
            )
            movie_count = func.count(MovieCollectionItem.id)
            available_count = func.coalesce(
                func.sum(case((Movie.is_available.is_(True), 1), else_=0)), 0
            )
            watched_count = func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                Movie.is_available.is_(True),
                                Movie.is_watched.is_(True),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            )
            in_progress_count = func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                Movie.is_available.is_(True),
                                Movie.is_watched.is_(False),
                                Movie.last_position_seconds > 0,
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            )
            session_count = func.coalesce(func.sum(watch_totals.c.session_count), 0)
            watched_seconds = func.coalesce(
                func.sum(watch_totals.c.total_watched_seconds), 0.0
            )
            last_added_at = func.max(MovieCollectionItem.added_at)
            completion_ratio = case(
                (
                    available_count > 0,
                    watched_count * 1.0 / func.nullif(available_count, 0),
                ),
                else_=0.0,
            )
            title_order = (func.lower(MovieCollection.name), MovieCollection.id)

            statement = (
                select(
                    MovieCollection,
                    movie_count,
                    available_count,
                    watched_count,
                    in_progress_count,
                    session_count,
                    watched_seconds,
                    last_added_at,
                )
                .outerjoin(
                    MovieCollectionItem,
                    MovieCollectionItem.collection_id == MovieCollection.id,
                )
                .outerjoin(Movie, Movie.id == MovieCollectionItem.movie_id)
                .outerjoin(watch_totals, watch_totals.c.movie_id == Movie.id)
                .group_by(MovieCollection.id)
            )

            if sort_by == "recently_added":
                ordering = (last_added_at.desc().nullslast(), *title_order)
            elif sort_by == "largest":
                ordering = (movie_count.desc(), *title_order)
            elif sort_by == "most_watched":
                ordering = (watched_seconds.desc(), session_count.desc(), *title_order)
            elif sort_by == "completion":
                ordering = (
                    completion_ratio.desc(),
                    watched_count.desc(),
                    available_count.desc(),
                    *title_order,
                )
            else:
                ordering = title_order

            rows = session.execute(statement.order_by(*ordering)).all()
            results: list[MovieCollectionInfo] = []
            for (
                collection,
                total_movies,
                available,
                watched,
                in_progress,
                sessions,
                seconds,
                last_added,
            ) in rows:
                available_value = int(available or 0)
                watched_value = int(watched or 0)
                completion = (
                    watched_value / available_value * 100.0
                    if available_value else 0.0
                )
                results.append(
                    MovieCollectionInfo(
                        id=collection.id,
                        name=collection.name,
                        description=collection.description,
                        movie_count=int(total_movies or 0),
                        available_count=available_value,
                        watched_count=watched_value,
                        in_progress_count=int(in_progress or 0),
                        session_count=int(sessions or 0),
                        total_watched_seconds=float(seconds or 0.0),
                        completion_percent=completion,
                        last_added_at=last_added,
                        created_at=collection.created_at,
                        updated_at=collection.updated_at,
                    )
                )
            return results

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
        try:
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
                session.flush()
                return True
        except IntegrityError:
            if self.contains_movie(collection_id, movie_id):
                return False
            raise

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
