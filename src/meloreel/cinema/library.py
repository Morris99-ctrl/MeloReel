"""Offline movie-folder scanning and local movie-catalogue operations."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

from sqlalchemy import case, func, or_, select

from meloreel.cinema.metadata import (
    METADATA_PIPELINE_VERSION,
    MovieArtworkStore,
    MovieMetadataExtractor,
)
from meloreel.database.connection import Database
from meloreel.core.library_relocation import (
    LibraryRelocationResult,
    relocate_library_location,
)
from meloreel.database.models import LibraryLocation, Movie, MovieCollectionItem, MovieWatchSession

logger = logging.getLogger("meloreel.cinema.library")


@dataclass(frozen=True, slots=True)
class MovieScanProgress:
    current: int
    total: int
    path: Path


@dataclass(frozen=True, slots=True)
class MovieScanResult:
    location_id: int
    files_found: int
    files_added: int
    files_updated: int
    files_unchanged: int
    files_failed: int
    errors: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class MovieListItem:
    id: int
    title: str
    year: int | None
    runtime_seconds: float | None
    genres: tuple[str, ...]
    path: str
    poster_path: str | None
    overview: str | None
    last_position_seconds: float
    is_watched: bool
    is_watchlisted: bool
    user_rating: float | None
    is_available: bool
    added_at: datetime | None = None
    last_watched_at: datetime | None = None
    watch_count: int = 0
    total_watched_seconds: float = 0.0


@dataclass(frozen=True, slots=True)
class MovieLibraryStatistics:
    movie_count: int
    watched_count: int
    watchlist_count: int
    session_count: int
    total_watched_seconds: float


class MovieLibraryService:
    """Manage movie locations and index video files without modifying originals."""

    def __init__(
        self,
        database: Database,
        artwork_directory: Path,
        *,
        metadata_extractor: MovieMetadataExtractor | None = None,
    ) -> None:
        self.database = database
        self.metadata_extractor = metadata_extractor or MovieMetadataExtractor()
        self.artwork_store = MovieArtworkStore(artwork_directory)

    def add_location(self, directory: Path) -> int:
        root = directory.expanduser().resolve()
        if not root.is_dir():
            raise ValueError(f"Movie library folder does not exist: {root}")
        with self.database.session() as session:
            existing = session.scalar(select(LibraryLocation).where(LibraryLocation.path == str(root)))
            if existing is not None:
                if existing.media_type != "movie":
                    raise ValueError(
                        "This folder is already registered as a music library. "
                        "Use a separate folder for the movie library."
                    )
                existing.is_enabled = True
                return existing.id
            location = LibraryLocation(path=str(root), media_type="movie", is_enabled=True)
            session.add(location)
            session.flush()
            return location.id

    def relocate_location(
        self, location_id: int, directory: Path
    ) -> LibraryRelocationResult:
        """Update a moved movie root while preserving catalogue and viewing state."""

        return relocate_library_location(
            self.database,
            location_id=location_id,
            new_directory=directory,
            media_type="movie",
            record_model=Movie,
            supported_extensions=self.metadata_extractor.supported_extensions,
        )

    def list_locations(self) -> list[tuple[int, str]]:
        with self.database.session() as session:
            locations = session.scalars(
                select(LibraryLocation)
                .where(LibraryLocation.media_type == "movie", LibraryLocation.is_enabled.is_(True))
                .order_by(func.lower(LibraryLocation.path))
            ).all()
            return [(item.id, item.path) for item in locations]

    def list_movies(
        self,
        *,
        location_id: int | None = None,
        filter_mode: str = "all",
        search: str = "",
        genre: str | None = None,
        year: int | None = None,
        sort_by: str = "title",
        collection_id: int | None = None,
    ) -> list[MovieListItem]:
        with self.database.session() as session:
            watch_totals = _watch_totals_subquery()
            watch_count = func.coalesce(watch_totals.c.watch_count, 0)
            watched_seconds = func.coalesce(watch_totals.c.total_watched_seconds, 0.0)
            statement = (
                select(Movie, watch_count, watched_seconds)
                .outerjoin(watch_totals, watch_totals.c.movie_id == Movie.id)
                .where(Movie.is_available.is_(True))
            )
            if location_id is not None:
                statement = statement.where(Movie.library_location_id == location_id)
            if collection_id is not None:
                statement = statement.join(
                    MovieCollectionItem,
                    MovieCollectionItem.movie_id == Movie.id,
                ).where(MovieCollectionItem.collection_id == collection_id)
            if filter_mode == "watchlist":
                statement = statement.where(Movie.is_watchlisted.is_(True))
            elif filter_mode == "watched":
                statement = statement.where(Movie.is_watched.is_(True))
            elif filter_mode == "unwatched":
                statement = statement.where(Movie.is_watched.is_(False))
            elif filter_mode == "continue_watching":
                statement = statement.where(
                    Movie.is_watched.is_(False), Movie.last_position_seconds > 0
                )
            query = search.strip()
            if query:
                pattern = f"%{query}%"
                statement = statement.where(
                    or_(Movie.title.ilike(pattern), Movie.overview.ilike(pattern))
                )
            if year is not None:
                statement = statement.where(Movie.year == int(year))

            title_order = func.lower(Movie.title)
            if sort_by == "recently_added":
                ordering = (Movie.added_at.desc(), title_order)
            elif sort_by == "recently_watched":
                statement = statement.where(Movie.last_watched_at.is_not(None))
                ordering = (Movie.last_watched_at.desc(), title_order)
            elif sort_by == "most_watched":
                statement = statement.where(watch_count > 0)
                ordering = (watched_seconds.desc(), watch_count.desc(), title_order)
            elif sort_by == "highest_rated":
                statement = statement.where(Movie.user_rating.is_not(None))
                ordering = (Movie.user_rating.desc(), title_order)
            elif sort_by == "year":
                ordering = (Movie.year.desc().nullslast(), title_order)
            elif sort_by == "collection_order" and collection_id is not None:
                ordering = (MovieCollectionItem.position, title_order)
            else:
                ordering = (title_order,)

            rows = session.execute(statement.order_by(*ordering)).all()
            items = [
                _to_list_item(
                    movie,
                    watch_count=int(count or 0),
                    total_watched_seconds=float(seconds or 0.0),
                )
                for movie, count, seconds in rows
            ]
            genre_key = str(genre or "").strip().casefold()
            if genre_key:
                items = [
                    item for item in items
                    if any(value.casefold() == genre_key for value in item.genres)
                ]
            return items

    def list_genres(self, *, location_id: int | None = None) -> list[str]:
        with self.database.session() as session:
            statement = select(Movie.genres_json).where(Movie.is_available.is_(True))
            if location_id is not None:
                statement = statement.where(Movie.library_location_id == location_id)
            genre_names: set[str] = set()
            for encoded in session.scalars(statement):
                try:
                    values = json.loads(encoded or "[]")
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                if isinstance(values, list):
                    genre_names.update(
                        str(value).strip() for value in values if str(value).strip()
                    )
            return sorted(genre_names, key=str.casefold)

    def list_years(self, *, location_id: int | None = None) -> list[int]:
        with self.database.session() as session:
            statement = (
                select(Movie.year)
                .where(Movie.is_available.is_(True), Movie.year.is_not(None))
                .distinct()
                .order_by(Movie.year.desc())
            )
            if location_id is not None:
                statement = statement.where(Movie.library_location_id == location_id)
            return [int(value) for value in session.scalars(statement).all()]

    def get_statistics(self, *, location_id: int | None = None) -> MovieLibraryStatistics:
        with self.database.session() as session:
            watch_totals = _watch_totals_subquery()
            statement = (
                select(
                    func.count(Movie.id),
                    func.coalesce(func.sum(case((Movie.is_watched.is_(True), 1), else_=0)), 0),
                    func.coalesce(func.sum(case((Movie.is_watchlisted.is_(True), 1), else_=0)), 0),
                    func.coalesce(func.sum(watch_totals.c.watch_count), 0),
                    func.coalesce(func.sum(watch_totals.c.total_watched_seconds), 0.0),
                )
                .outerjoin(watch_totals, watch_totals.c.movie_id == Movie.id)
                .where(Movie.is_available.is_(True))
            )
            if location_id is not None:
                statement = statement.where(Movie.library_location_id == location_id)
            row = session.execute(statement).one()
            return MovieLibraryStatistics(
                movie_count=int(row[0] or 0),
                watched_count=int(row[1] or 0),
                watchlist_count=int(row[2] or 0),
                session_count=int(row[3] or 0),
                total_watched_seconds=float(row[4] or 0.0),
            )

    def get_movie(self, movie_id: int) -> MovieListItem | None:
        with self.database.session() as session:
            movie = session.get(Movie, movie_id)
            return _to_list_item(movie) if movie is not None else None

    def scan_location(
        self,
        location_id: int,
        *,
        progress: Callable[[MovieScanProgress], None] | None = None,
    ) -> MovieScanResult:
        with self.database.session() as session:
            location = session.get(LibraryLocation, location_id)
            if location is None or location.media_type != "movie":
                raise ValueError(f"Movie library location {location_id} does not exist.")
            root = Path(location.path)
            if not root.is_dir():
                raise ValueError(f"Movie library folder is unavailable: {root}")

            files, discovery_errors = self._discover_files(root)
            seen_paths: set[str] = set()
            errors = list(discovery_errors)
            added = updated = unchanged = failed = 0
            total = len(files)

            for index, path in enumerate(files, start=1):
                path_text = str(path)
                seen_paths.add(path_text)
                try:
                    stat = path.stat()
                    signature = self.metadata_extractor.sidecar_signature(path)
                    existing = session.scalar(select(Movie).where(Movie.path == path_text))
                    unchanged_on_disk = (
                        existing is not None
                        and existing.file_size == stat.st_size
                        and existing.modified_at_ns == stat.st_mtime_ns
                        and existing.metadata_version == METADATA_PIPELINE_VERSION
                        and existing.metadata_signature == signature
                    )
                    if unchanged_on_disk:
                        existing.is_available = True
                        unchanged += 1
                    else:
                        metadata = self.metadata_extractor.extract(path)
                        poster_path = self.artwork_store.save(metadata.poster_source)
                        if existing is None:
                            movie = Movie(
                                library_location_id=location_id,
                                path=path_text,
                                file_size=stat.st_size,
                                modified_at_ns=stat.st_mtime_ns,
                                metadata_version=METADATA_PIPELINE_VERSION,
                                metadata_signature=signature,
                                title=metadata.title,
                                year=metadata.year,
                                overview=metadata.overview,
                                runtime_seconds=metadata.runtime_seconds,
                                genres_json=json.dumps(list(metadata.genres), ensure_ascii=False),
                                external_id=metadata.external_id,
                                poster_path=str(poster_path) if poster_path else None,
                            )
                            session.add(movie)
                            added += 1
                        else:
                            # Update catalogue metadata but preserve all personal viewing state.
                            existing.file_size = stat.st_size
                            existing.modified_at_ns = stat.st_mtime_ns
                            existing.metadata_version = METADATA_PIPELINE_VERSION
                            existing.metadata_signature = signature
                            existing.title = metadata.title
                            existing.year = metadata.year
                            existing.overview = metadata.overview
                            existing.runtime_seconds = metadata.runtime_seconds
                            existing.genres_json = json.dumps(list(metadata.genres), ensure_ascii=False)
                            existing.external_id = metadata.external_id
                            if poster_path is not None:
                                existing.poster_path = str(poster_path)
                            existing.is_available = True
                            updated += 1
                except Exception as exc:  # One corrupt NFO/poster must not abort the entire scan.
                    failed += 1
                    message = f"{path}: {type(exc).__name__}: {exc}"
                    errors.append(message)
                    logger.warning("Could not index movie file %s: %s", path, exc)

                if progress is not None:
                    progress(MovieScanProgress(index, total, path))

            if not discovery_errors:
                for movie in session.scalars(
                    select(Movie).where(Movie.library_location_id == location_id)
                ):
                    if movie.path not in seen_paths:
                        movie.is_available = False

            location.last_scanned_at = datetime.now(UTC)
            return MovieScanResult(
                location_id=location_id,
                files_found=total,
                files_added=added,
                files_updated=updated,
                files_unchanged=unchanged,
                files_failed=failed,
                errors=tuple(errors),
            )

    def set_watchlisted(self, movie_id: int, enabled: bool) -> None:
        with self.database.session() as session:
            movie = session.get(Movie, movie_id)
            if movie is None:
                raise ValueError(f"Movie {movie_id} does not exist.")
            movie.is_watchlisted = bool(enabled)

    def set_rating(self, movie_id: int, rating: float | None) -> None:
        if rating is not None and not 0 <= float(rating) <= 10:
            raise ValueError("Movie ratings must be between 0 and 10.")
        with self.database.session() as session:
            movie = session.get(Movie, movie_id)
            if movie is None:
                raise ValueError(f"Movie {movie_id} does not exist.")
            movie.user_rating = float(rating) if rating is not None else None

    def mark_watched(self, movie_id: int, watched: bool = True) -> None:
        with self.database.session() as session:
            movie = session.get(Movie, movie_id)
            if movie is None:
                raise ValueError(f"Movie {movie_id} does not exist.")
            movie.is_watched = bool(watched)
            if watched:
                movie.last_position_seconds = 0.0
                movie.last_watched_at = datetime.now(UTC)

    def _discover_files(self, root: Path) -> tuple[list[Path], list[str]]:
        supported = self.metadata_extractor.supported_extensions
        found: list[Path] = []
        errors: list[str] = []

        def on_walk_error(error: OSError) -> None:
            errors.append(str(error))
            logger.warning("Could not read part of movie library: %s", error)

        for current_root, directory_names, file_names in os.walk(root, onerror=on_walk_error, followlinks=False):
            directory_names[:] = [
                name for name in directory_names
                if not (Path(current_root) / name).is_symlink()
            ]
            for filename in file_names:
                candidate = Path(current_root) / filename
                if candidate.suffix.casefold() in supported and not candidate.is_symlink():
                    found.append(candidate.resolve())
        found.sort(key=lambda item: str(item).casefold())
        return found, errors


def _watch_totals_subquery():
    """Aggregate session counts and actual watched time once per movie."""

    return (
        select(
            MovieWatchSession.movie_id.label("movie_id"),
            func.count(MovieWatchSession.id).label("watch_count"),
            func.coalesce(func.sum(MovieWatchSession.watched_seconds), 0.0)
            .label("total_watched_seconds"),
        )
        .group_by(MovieWatchSession.movie_id)
        .subquery()
    )


def _to_list_item(
    movie: Movie,
    *,
    watch_count: int = 0,
    total_watched_seconds: float = 0.0,
) -> MovieListItem:
    try:
        raw_genres = json.loads(movie.genres_json or "[]")
        genres = tuple(str(item) for item in raw_genres if str(item).strip())
    except (TypeError, ValueError, json.JSONDecodeError):
        genres = ()
    return MovieListItem(
        id=movie.id,
        title=movie.title,
        year=movie.year,
        runtime_seconds=movie.runtime_seconds,
        genres=genres,
        path=movie.path,
        poster_path=movie.poster_path,
        overview=movie.overview,
        last_position_seconds=movie.last_position_seconds or 0.0,
        is_watched=movie.is_watched,
        is_watchlisted=movie.is_watchlisted,
        user_rating=movie.user_rating,
        is_available=movie.is_available,
        added_at=movie.added_at,
        last_watched_at=movie.last_watched_at,
        watch_count=watch_count,
        total_watched_seconds=total_watched_seconds,
    )
