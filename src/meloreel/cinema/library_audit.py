"""Read-only health checks for the local Cinema library."""

from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from stat import S_ISREG
from typing import Callable

from sqlalchemy import func, select

from meloreel.database.connection import Database
from meloreel.database.models import Movie

logger = logging.getLogger("meloreel.cinema.library_audit")


@dataclass(frozen=True, slots=True)
class MovieLibraryAuditProgress:
    completed: int
    total: int
    path: str


@dataclass(frozen=True, slots=True)
class MovieLibraryAuditIssue:
    movie_id: int
    title: str
    year: int | None
    path: str
    category: str
    detail: str


@dataclass(frozen=True, slots=True)
class MovieLibraryAuditReport:
    total_movies: int
    available_movies: int
    unavailable_movies: int
    files_checked: int
    issues: tuple[MovieLibraryAuditIssue, ...]

    @property
    def issue_counts(self) -> dict[str, int]:
        return dict(Counter(issue.category for issue in self.issues))

    @property
    def issue_count(self) -> int:
        return len(self.issues)


class MovieLibraryAuditService:
    """Inspect indexed Cinema metadata and local files without changing either.

    The audit never opens or hashes movie content. It checks filesystem metadata
    only, so large video files are not read and original media remains untouched.
    """

    def __init__(self, database: Database) -> None:
        self.database = database

    def run(
        self,
        *,
        progress: Callable[[MovieLibraryAuditProgress], None] | None = None,
    ) -> MovieLibraryAuditReport:
        with self.database.session() as session:
            movies = session.scalars(
                select(Movie).order_by(func.lower(Movie.title), Movie.path)
            ).all()

            issues: list[MovieLibraryAuditIssue] = []
            files_checked = 0
            available_movies = 0
            unavailable_movies = 0

            for index, movie in enumerate(movies, start=1):
                title = str(movie.title or "").strip()
                available = bool(movie.is_available)
                if available:
                    available_movies += 1
                else:
                    unavailable_movies += 1

                def add_issue(category: str, detail: str) -> None:
                    issues.append(
                        MovieLibraryAuditIssue(
                            movie_id=movie.id,
                            title=title or "Untitled movie",
                            year=movie.year,
                            path=movie.path,
                            category=category,
                            detail=detail,
                        )
                    )

                if not available:
                    add_issue(
                        "unavailable_entry",
                        "The database currently marks this movie unavailable.",
                    )

                if not title:
                    add_issue("missing_title", "Movie title is empty.")
                if movie.year is None:
                    add_issue("missing_year", "Release year metadata is missing.")
                if movie.runtime_seconds is None or movie.runtime_seconds <= 0:
                    add_issue(
                        "missing_runtime",
                        "A valid movie runtime is not available.",
                    )
                if not str(movie.overview or "").strip():
                    add_issue(
                        "missing_overview",
                        "No local movie description is available.",
                    )

                try:
                    raw_genres = json.loads(movie.genres_json or "[]")
                except (TypeError, ValueError, json.JSONDecodeError):
                    raw_genres = None
                if not isinstance(raw_genres, list) or not any(
                    isinstance(value, str) and value.strip()
                    for value in raw_genres
                ):
                    add_issue(
                        "missing_genres",
                        "No valid local genre metadata is assigned.",
                    )

                poster_value = str(movie.poster_path or "").strip()
                if not poster_value:
                    add_issue("missing_poster", "No local poster is assigned.")
                else:
                    try:
                        poster_stat = Path(poster_value).stat()
                    except OSError:
                        add_issue(
                            "broken_poster_reference",
                            "The assigned local poster file cannot be found or accessed.",
                        )
                    else:
                        if not S_ISREG(poster_stat.st_mode):
                            add_issue(
                                "broken_poster_reference",
                                "The assigned poster path is not a regular file.",
                            )

                movie_path = Path(movie.path)
                try:
                    file_stat = movie_path.stat()
                except FileNotFoundError:
                    if available:
                        add_issue(
                            "file_missing",
                            "The movie file is not present at its indexed path. A library scan may be needed.",
                        )
                except OSError as exc:
                    if available:
                        add_issue(
                            "file_access_error",
                            f"Could not inspect the indexed file: {type(exc).__name__}: {exc}",
                        )
                else:
                    if not S_ISREG(file_stat.st_mode):
                        if available:
                            add_issue(
                                "file_not_regular",
                                "The indexed movie path does not point to a regular file.",
                            )
                    else:
                        files_checked += 1
                        if file_stat.st_size != movie.file_size:
                            add_issue(
                                "file_size_changed",
                                f"Indexed size is {movie.file_size:,} bytes; current size is {file_stat.st_size:,} bytes.",
                            )

                if progress is not None:
                    progress(
                        MovieLibraryAuditProgress(index, len(movies), movie.path)
                    )

        issues.sort(
            key=lambda issue: (
                issue.category,
                issue.title.casefold(),
                issue.path.casefold(),
            )
        )
        return MovieLibraryAuditReport(
            total_movies=len(movies),
            available_movies=available_movies,
            unavailable_movies=unavailable_movies,
            files_checked=files_checked,
            issues=tuple(issues),
        )
