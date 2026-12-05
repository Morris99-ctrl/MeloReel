"""Database-backed listening analytics and monthly reporting."""

from __future__ import annotations

import calendar
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, tzinfo

from sqlalchemy import select, update

from meloreel.database.connection import Database
from meloreel.database.models import ListeningSession
from meloreel.music.library import TrackListItem


@dataclass(frozen=True, slots=True)
class RankedListeningItem:
    """A ranked artist, album, genre or track in a listening report."""

    label: str
    secondary: str | None
    listened_seconds: float
    plays: int


@dataclass(frozen=True, slots=True)
class DailyListening:
    """Total listening time attributed to one local calendar day."""

    day: date
    listened_seconds: float


@dataclass(frozen=True, slots=True)
class MonthlyListeningReport:
    """A snapshot of listening activity for one calendar month."""

    year: int
    month: int
    listened_seconds: float
    qualified_plays: int
    unique_tracks: int
    unique_artists: int
    top_tracks: tuple[RankedListeningItem, ...]
    top_artists: tuple[RankedListeningItem, ...]
    top_albums: tuple[RankedListeningItem, ...]
    top_genres: tuple[RankedListeningItem, ...]
    daily: tuple[DailyListening, ...]


class ListeningAnalyticsService:
    """Persist listening sessions and calculate local-calendar reports."""

    UNKNOWN_NAMES = {"", "unknown", "unknown artist", "unknown album"}

    def __init__(self, database: Database) -> None:
        self.database = database

    def start_session(self, track: TrackListItem, *, started_at: datetime | None = None) -> int:
        genres = [
            label.strip()
            for label in (track.genres or "").split(",")
            if label.strip() and label.strip().casefold() != "unclassified"
        ]
        started = _as_utc(started_at or datetime.now(UTC))
        session_row = ListeningSession(
            track_id=track.id,
            track_title=track.title,
            artist_name=_optional_name(track.artist, self.UNKNOWN_NAMES),
            album_title=_optional_name(track.album, self.UNKNOWN_NAMES),
            genres_json=json.dumps(list(dict.fromkeys(genres)), ensure_ascii=False),
            path_snapshot=track.path,
            duration_seconds=(
                float(track.duration_seconds)
                if track.duration_seconds is not None and track.duration_seconds > 0
                else None
            ),
            started_at=started,
        )
        with self.database.session() as session:
            session.add(session_row)
            session.flush()
            return int(session_row.id)

    def checkpoint_session(
        self,
        session_id: int,
        *,
        listened_seconds: float,
        last_position_ms: int,
        qualified_play: bool,
    ) -> None:
        with self.database.session() as session:
            row = session.get(ListeningSession, session_id)
            if row is None or row.ended_at is not None:
                return
            row.listened_seconds = max(0.0, float(listened_seconds))
            row.last_position_ms = max(0, int(last_position_ms))
            row.qualified_play = bool(qualified_play)

    def finish_session(
        self,
        session_id: int,
        *,
        listened_seconds: float,
        last_position_ms: int,
        qualified_play: bool,
        completed: bool = False,
        ended_at: datetime | None = None,
    ) -> None:
        with self.database.session() as session:
            row = session.get(ListeningSession, session_id)
            if row is None:
                return
            row.listened_seconds = max(0.0, float(listened_seconds))
            row.last_position_ms = max(0, int(last_position_ms))
            row.qualified_play = bool(qualified_play)
            row.completed = bool(row.completed or completed)
            if row.ended_at is None:
                row.ended_at = _as_utc(ended_at or datetime.now(UTC))

    def mark_completed(self, session_id: int) -> None:
        with self.database.session() as session:
            row = session.get(ListeningSession, session_id)
            if row is not None:
                row.completed = True

    def recover_interrupted_sessions(self, *, recovered_at: datetime | None = None) -> int:
        """Close unfinished rows left by an unexpected application shutdown."""

        timestamp = _as_utc(recovered_at or datetime.now(UTC))
        with self.database.session() as session:
            result = session.execute(
                update(ListeningSession)
                .where(ListeningSession.ended_at.is_(None))
                .values(ended_at=timestamp)
            )
            return int(result.rowcount or 0)

    def monthly_report(
        self,
        year: int,
        month: int,
        *,
        local_timezone: tzinfo | None = None,
        limit: int = 10,
    ) -> MonthlyListeningReport:
        """Build a monthly report using the computer's local calendar by default.

        Listening sessions are attributed to the local calendar date on which the
        session began. The stored timestamps remain UTC for portable persistence.
        """

        if month < 1 or month > 12:
            raise ValueError("month must be between 1 and 12")
        if limit < 1:
            raise ValueError("limit must be at least 1")

        zone = local_timezone or datetime.now().astimezone().tzinfo or UTC
        month_start = datetime(year, month, 1, tzinfo=zone).astimezone(UTC)
        if month == 12:
            next_month = datetime(year + 1, 1, 1, tzinfo=zone).astimezone(UTC)
        else:
            next_month = datetime(year, month + 1, 1, tzinfo=zone).astimezone(UTC)

        with self.database.session() as session:
            rows = list(
                session.scalars(
                    select(ListeningSession)
                    .where(
                        ListeningSession.started_at >= month_start,
                        ListeningSession.started_at < next_month,
                    )
                    .order_by(ListeningSession.started_at, ListeningSession.id)
                ).all()
            )

        total_seconds = 0.0
        qualified_plays = 0
        track_keys: set[tuple[str, str]] = set()
        artist_keys: set[str] = set()
        track_totals: dict[tuple[str, str], list[object]] = {}
        artist_totals: dict[str, list[object]] = {}
        album_totals: dict[tuple[str, str], list[object]] = {}
        genre_totals: dict[str, list[object]] = {}
        daily_seconds: dict[date, float] = defaultdict(float)

        for row in rows:
            seconds = max(0.0, float(row.listened_seconds or 0.0))
            if seconds <= 0:
                continue
            total_seconds += seconds
            plays = 1 if row.qualified_play else 0
            qualified_plays += plays
            local_started = _as_utc(row.started_at).astimezone(zone)
            daily_seconds[local_started.date()] += seconds

            track_key = (
                ("id", str(row.track_id))
                if row.track_id is not None
                else ("path", row.path_snapshot.casefold())
            )
            track_keys.add(track_key)
            _accumulate(
                track_totals,
                track_key,
                label=row.track_title,
                secondary=row.artist_name,
                seconds=seconds,
                plays=plays,
            )

            if _valid_name(row.artist_name, self.UNKNOWN_NAMES):
                artist_key = row.artist_name.strip().casefold()
                artist_keys.add(artist_key)
                _accumulate(
                    artist_totals,
                    artist_key,
                    label=row.artist_name.strip(),
                    secondary=None,
                    seconds=seconds,
                    plays=plays,
                )

            if _valid_name(row.album_title, self.UNKNOWN_NAMES):
                album_key = (
                    row.album_title.strip().casefold(),
                    (row.artist_name or "").strip().casefold(),
                )
                _accumulate(
                    album_totals,
                    album_key,
                    label=row.album_title.strip(),
                    secondary=row.artist_name,
                    seconds=seconds,
                    plays=plays,
                )

            try:
                genres = json.loads(row.genres_json or "[]")
            except (TypeError, json.JSONDecodeError):
                genres = []
            clean_genres = list(
                dict.fromkeys(
                    genre.strip()
                    for genre in genres
                    if isinstance(genre, str)
                    and genre.strip()
                    and genre.strip().casefold() != "unclassified"
                )
            )
            # Divide time evenly across multiple genres so genre totals do not
            # artificially inflate the overall monthly listening total.
            if clean_genres:
                share = seconds / len(clean_genres)
                for genre in clean_genres:
                    genre_key = genre.casefold()
                    _accumulate(
                        genre_totals,
                        genre_key,
                        label=genre,
                        secondary=None,
                        seconds=share,
                        plays=plays,
                    )

        days_in_month = calendar.monthrange(year, month)[1]
        daily = tuple(
            DailyListening(date(year, month, day), daily_seconds.get(date(year, month, day), 0.0))
            for day in range(1, days_in_month + 1)
        )
        return MonthlyListeningReport(
            year=year,
            month=month,
            listened_seconds=total_seconds,
            qualified_plays=qualified_plays,
            unique_tracks=len(track_keys),
            unique_artists=len(artist_keys),
            top_tracks=_rank(track_totals, limit, plays_first=True),
            top_artists=_rank(artist_totals, limit),
            top_albums=_rank(album_totals, limit),
            top_genres=_rank(genre_totals, limit),
            daily=daily,
        )


def _optional_name(value: str | None, unknown_names: set[str]) -> str | None:
    if value is None or value.strip().casefold() in unknown_names:
        return None
    return value.strip()


def _valid_name(value: str | None, unknown_names: set[str]) -> bool:
    return value is not None and value.strip().casefold() not in unknown_names


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        # SQLite returns timezone-aware DateTime columns as naive values. All
        # MeloReel writes these fields as UTC, so restore that interpretation.
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _accumulate(
    target: dict[str, list[object]] | dict[tuple[str, str], list[object]],
    key: object,
    *,
    label: str,
    secondary: str | None,
    seconds: float,
    plays: int,
) -> None:
    item = target.get(key)  # type: ignore[arg-type]
    if item is None:
        target[key] = [label, secondary, seconds, plays]  # type: ignore[index]
    else:
        item[2] = float(item[2]) + seconds
        item[3] = int(item[3]) + plays


def _rank(
    values: dict[object, list[object]], limit: int, *, plays_first: bool = False
) -> tuple[RankedListeningItem, ...]:
    ranked = [
        RankedListeningItem(
            label=str(value[0]),
            secondary=str(value[1]) if value[1] else None,
            listened_seconds=float(value[2]),
            plays=int(value[3]),
        )
        for value in values.values()
    ]
    if plays_first:
        ranked.sort(key=lambda item: (item.plays, item.listened_seconds, item.label.casefold()), reverse=True)
    else:
        ranked.sort(key=lambda item: (item.listened_seconds, item.plays, item.label.casefold()), reverse=True)
    return tuple(ranked[:limit])
