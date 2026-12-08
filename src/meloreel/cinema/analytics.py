"""Monthly Cinema viewing analytics derived from durable watch sessions."""

from __future__ import annotations

import calendar
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo

from sqlalchemy import select

from meloreel.database.connection import Database
from meloreel.database.models import Movie, MovieWatchSession


@dataclass(frozen=True, slots=True)
class RankedViewingMovie:
    """One movie ranked by recorded viewing time for a reporting period."""

    movie_id: int
    title: str
    watched_seconds: float
    sessions: int
    completions: int


@dataclass(frozen=True, slots=True)
class RankedViewingGenre:
    """One genre's proportionally attributed viewing time."""

    label: str
    watched_seconds: float


@dataclass(frozen=True, slots=True)
class DailyViewing:
    """Recorded viewing time attributed to one local calendar day."""

    day: date
    watched_seconds: float


@dataclass(frozen=True, slots=True)
class MonthlyViewingReport:
    """A snapshot of Cinema viewing activity for one local calendar month."""

    year: int
    month: int
    watched_seconds: float
    sessions: int
    unique_movies: int
    completed_sessions: int
    top_movies: tuple[RankedViewingMovie, ...]
    top_genres: tuple[RankedViewingGenre, ...]
    daily: tuple[DailyViewing, ...]


class CinemaViewingAnalyticsService:
    """Calculate local-calendar viewing reports without creating new records."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def monthly_report(
        self,
        year: int,
        month: int,
        *,
        local_timezone: tzinfo | None = None,
        limit: int = 10,
    ) -> MonthlyViewingReport:
        """Aggregate watch sessions by their local start date.

        A session contributes its checkpointed watched time, even if the session
        has not yet been closed. Completion counts use the persisted completed
        flag and are not inferred from elapsed wall-clock time. Genre time is
        divided evenly across a movie's known genres to avoid double counting.
        """

        if isinstance(month, bool) or not isinstance(month, int) or not 1 <= month <= 12:
            raise ValueError("month must be between 1 and 12")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")

        zone = local_timezone or datetime.now().astimezone().tzinfo or UTC
        month_start = datetime(year, month, 1, tzinfo=zone).astimezone(UTC)
        if month == 12:
            next_month = datetime(year + 1, 1, 1, tzinfo=zone).astimezone(UTC)
        else:
            next_month = datetime(year, month + 1, 1, tzinfo=zone).astimezone(UTC)

        with self.database.session() as session:
            rows = session.execute(
                select(
                    MovieWatchSession.movie_id,
                    Movie.title,
                    Movie.genres_json,
                    MovieWatchSession.started_at,
                    MovieWatchSession.watched_seconds,
                    MovieWatchSession.completed,
                )
                .join(Movie, Movie.id == MovieWatchSession.movie_id)
                .where(
                    MovieWatchSession.started_at >= month_start,
                    MovieWatchSession.started_at < next_month,
                )
                .order_by(MovieWatchSession.started_at, MovieWatchSession.id)
            ).all()

        movie_totals: dict[int, dict[str, object]] = {}
        genre_totals: dict[str, list[object]] = {}
        daily_totals: dict[date, float] = defaultdict(float)
        total_seconds = 0.0
        completed_sessions = 0

        for movie_id, title, genres_json, started_at, watched_seconds, completed in rows:
            seconds = max(0.0, float(watched_seconds or 0.0))
            total_seconds += seconds
            completed_sessions += int(bool(completed))

            local_day = _as_utc(started_at).astimezone(zone).date()
            daily_totals[local_day] += seconds

            aggregate = movie_totals.setdefault(
                int(movie_id),
                {
                    "title": str(title),
                    "watched_seconds": 0.0,
                    "sessions": 0,
                    "completions": 0,
                },
            )
            aggregate["watched_seconds"] = float(aggregate["watched_seconds"]) + seconds
            aggregate["sessions"] = int(aggregate["sessions"]) + 1
            aggregate["completions"] = int(aggregate["completions"]) + int(bool(completed))

            try:
                parsed_genres = json.loads(genres_json or "[]")
            except (TypeError, json.JSONDecodeError):
                parsed_genres = []
            genres = list(
                dict.fromkeys(
                    item.strip()
                    for item in parsed_genres
                    if isinstance(item, str)
                    and item.strip()
                    and item.strip().casefold() != "unclassified"
                )
            ) if isinstance(parsed_genres, list) else []
            if genres:
                share = seconds / len(genres)
                for genre in genres:
                    key = genre.casefold()
                    genre_aggregate = genre_totals.setdefault(key, [genre, 0.0])
                    genre_aggregate[1] = float(genre_aggregate[1]) + share

        ranked_movies = sorted(
            movie_totals.items(),
            key=lambda item: (
                -float(item[1]["watched_seconds"]),
                -int(item[1]["sessions"]),
                str(item[1]["title"]).casefold(),
                item[0],
            ),
        )
        top_movies = tuple(
            RankedViewingMovie(
                movie_id=movie_id,
                title=str(values["title"]),
                watched_seconds=float(values["watched_seconds"]),
                sessions=int(values["sessions"]),
                completions=int(values["completions"]),
            )
            for movie_id, values in ranked_movies[:limit]
        )
        ranked_genres = sorted(
            genre_totals.values(),
            key=lambda item: (-float(item[1]), str(item[0]).casefold()),
        )
        top_genres = tuple(
            RankedViewingGenre(label=str(values[0]), watched_seconds=float(values[1]))
            for values in ranked_genres[:limit]
        )
        days_in_month = calendar.monthrange(year, month)[1]
        daily = tuple(
            DailyViewing(
                day=date(year, month, day),
                watched_seconds=daily_totals.get(date(year, month, day), 0.0),
            )
            for day in range(1, days_in_month + 1)
        )

        return MonthlyViewingReport(
            year=year,
            month=month,
            watched_seconds=total_seconds,
            sessions=len(rows),
            unique_movies=len(movie_totals),
            completed_sessions=completed_sessions,
            top_movies=top_movies,
            top_genres=top_genres,
            daily=daily,
        )


def _as_utc(value: datetime) -> datetime:
    """Normalise SQLite's naive UTC datetimes and aware timestamps."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
