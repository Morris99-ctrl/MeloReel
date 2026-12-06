"""Persistent, rule-based smart playlists evaluated against the live music library."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import joinedload, selectinload

from meloreel.database.connection import Database
from meloreel.database.models import (
    Album,
    Artist,
    Genre,
    ListeningSession,
    SmartPlaylist,
    Track,
    TrackGenre,
)
from meloreel.music.library import TrackListItem


RULE_FIELDS = (
    ("title", "Track title"),
    ("artist", "Artist"),
    ("album", "Album"),
    ("genre", "Genre"),
    ("duration", "Duration (seconds)"),
    ("year", "Release year"),
    ("codec", "Audio codec"),
    ("bitrate", "Bitrate (kbps)"),
    ("lossless", "Lossless"),
    ("play_count", "Qualified play count"),
    ("listened_time", "Total listened time (seconds)"),
    ("last_played", "Last played"),
)

FIELD_OPERATORS: dict[str, tuple[tuple[str, str], ...]] = {
    "title": (
        ("contains", "contains"),
        ("equals", "is"),
        ("starts_with", "starts with"),
        ("is_set", "is set"),
    ),
    "artist": (
        ("contains", "contains"),
        ("equals", "is"),
        ("starts_with", "starts with"),
        ("is_set", "is set"),
    ),
    "album": (
        ("contains", "contains"),
        ("equals", "is"),
        ("starts_with", "starts with"),
        ("is_set", "is set"),
    ),
    "genre": (
        ("contains", "contains"),
        ("equals", "is"),
        ("starts_with", "starts with"),
        ("is_set", "is set"),
    ),
    "codec": (
        ("contains", "contains"),
        ("equals", "is"),
        ("starts_with", "starts with"),
        ("is_set", "is set"),
    ),
    "duration": (
        ("equals", "is"),
        ("greater_than", "is greater than"),
        ("less_than", "is less than"),
        ("between", "is between"),
        ("is_set", "is set"),
    ),
    "year": (
        ("equals", "is"),
        ("greater_than", "is after"),
        ("less_than", "is before"),
        ("between", "is between"),
        ("is_set", "is set"),
    ),
    "bitrate": (
        ("equals", "is"),
        ("greater_than", "is greater than"),
        ("less_than", "is less than"),
        ("between", "is between"),
        ("is_set", "is set"),
    ),
    "lossless": (("is", "is"),),
    "play_count": (
        ("equals", "is"),
        ("greater_than", "is greater than"),
        ("less_than", "is less than"),
        ("between", "is between"),
    ),
    "listened_time": (
        ("equals", "is"),
        ("greater_than", "is greater than"),
        ("less_than", "is less than"),
        ("between", "is between"),
    ),
    "last_played": (
        ("within_days", "was within the last N days"),
        ("older_than_days", "was more than N days ago"),
        ("is_set", "has been played"),
    ),
}


@dataclass(frozen=True, slots=True)
class SmartPlaylistRule:
    field: str
    operator: str
    value: Any = None


@dataclass(frozen=True, slots=True)
class SmartPlaylistSummary:
    id: int
    name: str
    description: str | None
    match_all: bool
    rules: tuple[SmartPlaylistRule, ...]


@dataclass(frozen=True, slots=True)
class SmartPlaylistPreview:
    tracks: tuple[TrackListItem, ...]
    total_count: int
    truncated: bool


def _clean_name(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Smart playlist name must be text.")
    cleaned = " ".join(value.split()).strip()
    if not cleaned:
        raise ValueError("Smart playlist name cannot be empty.")
    if len(cleaned) > 160:
        raise ValueError("Smart playlist names cannot exceed 160 characters.")
    return cleaned


def _clean_description(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Smart playlist description must be text.")
    cleaned = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(cleaned) > 2000:
        raise ValueError("Smart playlist descriptions cannot exceed 2,000 characters.")
    return cleaned or None


def _number(value: Any, field: str) -> float | int:
    if isinstance(value, bool):
        raise ValueError(f"A numeric value is required for {field}.")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"A numeric value is required for {field}.") from exc
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError(f"The value for {field} must be a finite, non-negative number.")
    if field in {"year", "last_played"}:
        if not parsed.is_integer():
            raise ValueError(
                "Release year must be a whole number."
                if field == "year"
                else "The day count must be a whole number."
            )
        return int(parsed)
    return parsed


def _normalise_rule(rule: SmartPlaylistRule | dict[str, Any]) -> SmartPlaylistRule:
    if isinstance(rule, SmartPlaylistRule):
        field, operator, value = rule.field, rule.operator, rule.value
    elif isinstance(rule, dict):
        field = rule.get("field")
        operator = rule.get("operator")
        value = rule.get("value")
    else:
        raise ValueError("Each smart playlist rule must be a rule object.")

    if not isinstance(field, str) or field not in FIELD_OPERATORS:
        raise ValueError(f"Unsupported smart playlist field: {field!r}.")
    if not isinstance(operator, str) or operator not in {
        key for key, _label in FIELD_OPERATORS[field]
    }:
        raise ValueError(f"Unsupported operator for {field}.")

    if operator == "is_set":
        return SmartPlaylistRule(field, operator, None)

    if field == "lossless":
        if not isinstance(value, bool):
            raise ValueError("Choose true or false for the Lossless rule.")
        return SmartPlaylistRule(field, operator, value)

    if field in {"title", "artist", "album", "genre", "codec"}:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"A value is required for the {field} rule.")
        cleaned = value.strip()
        if len(cleaned) > 512:
            raise ValueError("Smart playlist text values cannot exceed 512 characters.")
        return SmartPlaylistRule(field, operator, cleaned)

    if field == "last_played":
        days = _number(value, field)
        if days < 1:
            raise ValueError("Last played day counts must be at least 1.")
        return SmartPlaylistRule(field, operator, days)

    if operator == "between":
        if isinstance(value, str):
            parts = value.split(",")
        else:
            parts = value if isinstance(value, (tuple, list)) else ()
        if len(parts) != 2:
            raise ValueError("Enter both ends of the numeric range, separated by a comma.")
        lower = _number(parts[0], field)
        upper = _number(parts[1], field)
        if lower > upper:
            raise ValueError("The lower end of a range cannot exceed its upper end.")
        return SmartPlaylistRule(field, operator, (lower, upper))

    return SmartPlaylistRule(field, operator, _number(value, field))


def normalise_rules(
    rules: list[SmartPlaylistRule | dict[str, Any]]
    | tuple[SmartPlaylistRule | dict[str, Any], ...],
) -> tuple[SmartPlaylistRule, ...]:
    if not isinstance(rules, (list, tuple)) or not rules:
        raise ValueError("Add at least one rule to the smart playlist.")
    if len(rules) > 10:
        raise ValueError("A smart playlist can contain at most 10 rules.")
    return tuple(_normalise_rule(rule) for rule in rules)


def _encode_rules(rules: tuple[SmartPlaylistRule, ...]) -> str:
    return json.dumps(
        {
            "version": 1,
            "rules": [
                {
                    "field": rule.field,
                    "operator": rule.operator,
                    "value": list(rule.value)
                    if isinstance(rule.value, tuple)
                    else rule.value,
                }
                for rule in rules
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def _decode_rules(raw: str) -> tuple[SmartPlaylistRule, ...]:
    try:
        document = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError("The saved smart playlist rules are invalid.") from exc
    if (
        not isinstance(document, dict)
        or document.get("version") != 1
        or not isinstance(document.get("rules"), list)
    ):
        raise RuntimeError("The saved smart playlist uses an unsupported rule format.")
    try:
        return normalise_rules(document["rules"])
    except ValueError as exc:
        raise RuntimeError(f"The saved smart playlist rules are invalid: {exc}") from exc


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _text_condition(column, operator: str, value: str):
    escaped = _escape_like(value)
    if operator == "contains":
        return column.ilike(f"%{escaped}%", escape="\\")
    if operator == "equals":
        return column.ilike(escaped, escape="\\")
    if operator == "starts_with":
        return column.ilike(f"{escaped}%", escape="\\")
    raise ValueError(f"Unsupported text operator: {operator}.")


def _condition(rule: SmartPlaylistRule):
    field, operator, value = rule.field, rule.operator, rule.value

    if field == "title":
        column = Track.title
    elif field == "artist":
        if operator == "is_set":
            return Track.artist_id.is_not(None)
        return Track.artist.has(_text_condition(Artist.name, operator, value))
    elif field == "album":
        if operator == "is_set":
            return Track.album_id.is_not(None)
        return Track.album.has(_text_condition(Album.title, operator, value))
    elif field == "genre":
        if operator == "is_set":
            return Track.track_genres.any()
        return Track.track_genres.any(
            TrackGenre.genre.has(_text_condition(Genre.name, operator, value))
        )
    elif field == "codec":
        column = Track.codec
    elif field == "duration":
        column = Track.duration_seconds
    elif field == "year":
        column = func.coalesce(Album.release_year, Track.release_year)
    elif field == "bitrate":
        column = Track.bitrate_kbps
    elif field == "lossless":
        return Track.is_lossless.is_(value)
    elif field == "play_count":
        column = (
            select(func.count(ListeningSession.id))
            .where(
                ListeningSession.track_id == Track.id,
                ListeningSession.qualified_play.is_(True),
            )
            .correlate(Track)
            .scalar_subquery()
        )
    elif field == "listened_time":
        column = (
            select(func.coalesce(func.sum(ListeningSession.listened_seconds), 0.0))
            .where(
                ListeningSession.track_id == Track.id,
                ListeningSession.listened_seconds > 0,
            )
            .correlate(Track)
            .scalar_subquery()
        )
    elif field == "last_played":
        last_played = (
            select(func.max(ListeningSession.started_at))
            .where(
                ListeningSession.track_id == Track.id,
                ListeningSession.listened_seconds > 0,
            )
            .correlate(Track)
            .scalar_subquery()
        )
        if operator == "is_set":
            return last_played.is_not(None)
        cutoff = datetime.now(UTC) - timedelta(days=int(value))
        if operator == "within_days":
            return last_played >= cutoff
        if operator == "older_than_days":
            return and_(last_played.is_not(None), last_played < cutoff)
        raise ValueError(f"Unsupported operator for {field}.")
    else:
        raise ValueError(f"Unsupported smart playlist field: {field}.")

    if operator == "is_set":
        return column.is_not(None)
    if field in {"title", "codec"}:
        return _text_condition(column, operator, value)
    if operator == "equals":
        return column == value
    if operator == "greater_than":
        return column > value
    if operator == "less_than":
        return column < value
    if operator == "between":
        return column.between(value[0], value[1])
    raise ValueError(f"Unsupported operator for {field}.")


def _to_track_item(track: Track) -> TrackListItem:
    genre_links = sorted(track.track_genres, key=lambda item: item.genre.name.casefold())
    album = track.album
    return TrackListItem(
        id=track.id,
        title=track.title,
        artist=track.artist.name if track.artist else "Unknown Artist",
        album=album.title if album else "Unknown Album",
        genres=", ".join(link.genre.name for link in genre_links),
        duration_seconds=track.duration_seconds,
        path=track.path,
        artwork_path=track.artwork_path or (album.artwork_path if album else None),
        mime_type=track.mime_type,
        codec=track.codec,
        genre_tooltip="\n".join(
            f"{link.genre.name}: {link.source}"
            + (f" (relative model score: {link.confidence:.2f})" if link.confidence is not None else "")
            + (f" · {link.model_id}" if link.model_id else "")
            for link in genre_links
        ) or None,
        album_artist=(
            album.artist.name
            if album and album.artist
            else (track.artist.name if track.artist else None)
        ),
        release_year=(
            album.release_year
            if album and album.release_year is not None
            else track.release_year
        ),
        disc_number=track.disc_number,
        track_number=track.track_number,
    )


class SmartPlaylistService:
    """Create and evaluate smart playlists without materialising memberships."""

    def __init__(self, database: Database) -> None:
        self.database = database

    @staticmethod
    def _summary(row: SmartPlaylist) -> SmartPlaylistSummary:
        return SmartPlaylistSummary(
            id=row.id,
            name=row.name,
            description=row.description,
            match_all=row.match_all,
            rules=_decode_rules(row.rules_json),
        )

    def create_smart_playlist(
        self,
        name: str,
        rules: list[SmartPlaylistRule] | tuple[SmartPlaylistRule, ...],
        *,
        match_all: bool = True,
        description: str | None = None,
    ) -> int:
        cleaned_name = _clean_name(name)
        cleaned_description = _clean_description(description)
        if not isinstance(match_all, bool):
            raise ValueError("Smart playlist matching mode must be AND or OR.")
        normalised = normalise_rules(rules)
        with self.database.session() as session:
            duplicate = session.scalar(
                select(SmartPlaylist.id).where(
                    SmartPlaylist.name_key == cleaned_name.casefold()
                )
            )
            if duplicate is not None:
                raise ValueError(f'A smart playlist named "{cleaned_name}" already exists.')
            row = SmartPlaylist(
                name=cleaned_name,
                name_key=cleaned_name.casefold(),
                description=cleaned_description,
                match_all=match_all,
                rules_json=_encode_rules(normalised),
            )
            session.add(row)
            session.flush()
            return int(row.id)

    def update_smart_playlist(
        self,
        playlist_id: int,
        name: str,
        rules: list[SmartPlaylistRule] | tuple[SmartPlaylistRule, ...],
        *,
        match_all: bool = True,
        description: str | None = None,
    ) -> bool:
        cleaned_name = _clean_name(name)
        cleaned_description = _clean_description(description)
        if not isinstance(match_all, bool):
            raise ValueError("Smart playlist matching mode must be AND or OR.")
        normalised = normalise_rules(rules)
        with self.database.session() as session:
            row = session.get(SmartPlaylist, playlist_id)
            if row is None:
                return False
            duplicate = session.scalar(
                select(SmartPlaylist.id).where(
                    SmartPlaylist.name_key == cleaned_name.casefold(),
                    SmartPlaylist.id != playlist_id,
                )
            )
            if duplicate is not None:
                raise ValueError(f'A smart playlist named "{cleaned_name}" already exists.')
            row.name = cleaned_name
            row.name_key = cleaned_name.casefold()
            row.description = cleaned_description
            row.match_all = match_all
            row.rules_json = _encode_rules(normalised)
            return True

    def get_smart_playlist(self, playlist_id: int) -> SmartPlaylistSummary | None:
        with self.database.session() as session:
            row = session.get(SmartPlaylist, playlist_id)
            return self._summary(row) if row is not None else None

    def list_smart_playlists(self) -> list[SmartPlaylistSummary]:
        with self.database.session() as session:
            rows = session.scalars(
                select(SmartPlaylist).order_by(SmartPlaylist.name.collate("NOCASE"))
            ).all()
            return [self._summary(row) for row in rows]

    def delete_smart_playlist(self, playlist_id: int) -> bool:
        with self.database.session() as session:
            row = session.get(SmartPlaylist, playlist_id)
            if row is None:
                return False
            session.delete(row)
            return True

    def preview_smart_playlist(
        self, playlist_id: int, *, limit: int | None = 500
    ) -> SmartPlaylistPreview:
        summary = self.get_smart_playlist(playlist_id)
        if summary is None:
            raise ValueError("The selected smart playlist no longer exists.")
        return self.preview_rules(summary.rules, match_all=summary.match_all, limit=limit)

    def preview_rules(
        self,
        rules: list[SmartPlaylistRule] | tuple[SmartPlaylistRule, ...],
        *,
        match_all: bool = True,
        limit: int | None = 500,
    ) -> SmartPlaylistPreview:
        if not isinstance(match_all, bool):
            raise ValueError("Smart playlist matching mode must be AND or OR.")
        if limit is not None and (
            isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 5000
        ):
            raise ValueError("Preview limit must be between 1 and 5,000 tracks, or None for all matches.")
        normalised = normalise_rules(rules)
        conditions = [_condition(rule) for rule in normalised]
        combined = and_(*conditions) if match_all else or_(*conditions)

        options = (
            joinedload(Track.artist),
            joinedload(Track.album).joinedload(Album.artist),
            selectinload(Track.track_genres).joinedload(TrackGenre.genre),
        )
        with self.database.session() as session:
            count_statement = (
                select(func.count(Track.id))
                .select_from(Track)
                .outerjoin(Album, Track.album_id == Album.id)
                .where(Track.is_available.is_(True), combined)
            )
            total_count = int(session.scalar(count_statement) or 0)

            track_statement = (
                select(Track)
                .outerjoin(Album, Track.album_id == Album.id)
                .options(*options)
                .where(Track.is_available.is_(True), combined)
                .order_by(Track.title.collate("NOCASE"), Track.path)
            )
            if limit is not None:
                track_statement = track_statement.limit(limit)
            tracks = session.scalars(track_statement).unique().all()
            return SmartPlaylistPreview(
                tracks=tuple(_to_track_item(track) for track in tracks),
                total_count=total_count,
                truncated=limit is not None and total_count > len(tracks),
            )
