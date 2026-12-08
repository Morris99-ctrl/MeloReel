"""Deterministic, offline movie recommendations from local viewing signals."""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy import func, select

from meloreel.database.connection import Database
from meloreel.database.models import Movie, MovieWatchSession


@dataclass(frozen=True, slots=True)
class MovieRecommendation:
    """A local movie suggestion with an explainable match reason."""

    movie_id: int
    title: str
    year: int | None
    genres: tuple[str, ...]
    score: float
    reason: str
    is_watchlisted: bool


class MovieRecommendationService:
    """Recommend available, unstarted movies using the local movie catalogue."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def recommend(
        self,
        *,
        location_id: int | None = None,
        limit: int = 12,
    ) -> list[MovieRecommendation]:
        """Rank suggestions from ratings, completed viewing and watch sessions.

        A selected library location scopes both the preference profile and the
        candidate pool. Unavailable and already-started movies can inform the
        profile, but are never returned as suggestions.
        """

        safe_limit = max(1, min(int(limit), 50))
        watch_totals = (
            select(
                MovieWatchSession.movie_id.label("movie_id"),
                func.count(MovieWatchSession.id).label("watch_count"),
                func.coalesce(func.sum(MovieWatchSession.watched_seconds), 0.0).label(
                    "watched_seconds"
                ),
            )
            .group_by(MovieWatchSession.movie_id)
            .subquery()
        )
        watch_count_column = func.coalesce(watch_totals.c.watch_count, 0)
        watched_seconds_column = func.coalesce(watch_totals.c.watched_seconds, 0.0)

        statement = (
            select(Movie, watch_count_column, watched_seconds_column)
            .outerjoin(watch_totals, watch_totals.c.movie_id == Movie.id)
        )
        if location_id is not None:
            statement = statement.where(Movie.library_location_id == location_id)

        with self.database.session() as session:
            rows = session.execute(
                statement.order_by(func.lower(Movie.title), Movie.id)
            ).all()

        genre_totals: dict[str, float] = {}
        genre_counts: dict[str, int] = {}
        parsed_genres: dict[int, tuple[str, ...]] = {}

        for movie, watch_count, watched_seconds in rows:
            genres = _parse_genres(movie.genres_json)
            parsed_genres[movie.id] = genres
            has_viewing_signal = bool(
                movie.is_watched
                or movie.last_watched_at is not None
                or int(watch_count or 0) > 0
            )
            if movie.user_rating is None and not has_viewing_signal:
                continue
            if not genres:
                continue

            behaviour_signal = 0.0
            if has_viewing_signal:
                count = max(0, int(watch_count or 0))
                seconds = max(0.0, float(watched_seconds or 0.0))
                behaviour_signal = 0.75 + min(
                    0.75,
                    max(0, count - 1) * 0.15 + min(seconds, 10_800.0) / 10_800.0 * 0.25,
                )
            rating_signal = (
                (float(movie.user_rating) - 5.0) / 5.0 * 1.5
                if movie.user_rating is not None
                else 0.0
            )
            movie_signal = behaviour_signal + rating_signal

            for genre in genres:
                key = genre.casefold()
                genre_totals[key] = genre_totals.get(key, 0.0) + movie_signal
                genre_counts[key] = genre_counts.get(key, 0) + 1

        genre_affinity = {
            key: total / genre_counts[key]
            for key, total in genre_totals.items()
            if genre_counts.get(key, 0) > 0
        }

        recommendations: list[MovieRecommendation] = []
        for movie, watch_count, _watched_seconds in rows:
            if not movie.is_available or movie.is_watched:
                continue
            if movie.last_position_seconds > 0:
                continue
            if int(watch_count or 0) > 0 or movie.last_watched_at is not None:
                continue

            genres = parsed_genres.get(movie.id, ())
            genre_signal = (
                sum(genre_affinity.get(genre.casefold(), 0.0) for genre in genres)
                / len(genres)
                if genres
                else 0.0
            )
            is_watchlisted = bool(movie.is_watchlisted)
            if genre_signal <= 0 and not is_watchlisted:
                continue

            score = min(1.0, max(0.0, genre_signal) / 1.5)
            if is_watchlisted:
                score = min(1.0, score + 0.08)

            matching_genres = sorted(
                (
                    (genre, genre_affinity.get(genre.casefold(), 0.0))
                    for genre in genres
                    if genre_affinity.get(genre.casefold(), 0.0) > 0.05
                ),
                key=lambda item: (-item[1], item[0].casefold()),
            )
            if matching_genres:
                preferred = ", ".join(genre for genre, _value in matching_genres[:2])
                reason = f"Matches your interest in {preferred}"
                if is_watchlisted:
                    reason += " · Already on your watchlist"
            else:
                reason = "Already on your watchlist"

            recommendations.append(
                MovieRecommendation(
                    movie_id=movie.id,
                    title=movie.title,
                    year=movie.year,
                    genres=genres,
                    score=score,
                    reason=reason,
                    is_watchlisted=is_watchlisted,
                )
            )

        recommendations.sort(
            key=lambda item: (
                -item.score,
                -int(item.is_watchlisted),
                item.title.casefold(),
                item.movie_id,
            )
        )
        return recommendations[:safe_limit]


def _parse_genres(encoded: str | None) -> tuple[str, ...]:
    try:
        values = json.loads(encoded or "[]")
    except (TypeError, ValueError, json.JSONDecodeError):
        return ()
    if not isinstance(values, list):
        return ()
    genres: list[str] = []
    seen: set[str] = set()
    for value in values:
        genre = str(value).strip()
        key = genre.casefold()
        if genre and key not in seen:
            genres.append(genre)
            seen.add(key)
    return tuple(genres)
