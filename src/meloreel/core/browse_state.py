"""Persist the user's current music browsing context in existing app settings."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select

from meloreel.database.connection import Database
from meloreel.database.models.app_setting import AppSetting


_VALID_TABS = frozenset({"tracks", "albums", "artists", "playlist"})
_LOCATION_KEY = "music.browse.location_id"
_SEARCH_KEY = "music.browse.search"
_GENRE_KEY = "music.browse.genre"
_TAB_KEY = "music.browse.tab"
_STATE_KEYS = (_LOCATION_KEY, _SEARCH_KEY, _GENRE_KEY, _TAB_KEY)


@dataclass(frozen=True, slots=True)
class MusicBrowseState:
    """The small, non-sensitive set of controls restored when Music is reopened."""

    location_id: int | None = None
    search_text: str = ""
    genre_filter: str | None = None
    active_tab: str = "tracks"


class MusicBrowseStateService:
    """Store Music browser state without adding tables or changing the schema."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def load(self) -> MusicBrowseState:
        """Load saved state, ignoring malformed or unsupported persisted values."""

        with self.database.session() as session:
            rows = session.scalars(
                select(AppSetting).where(AppSetting.key.in_(_STATE_KEYS))
            ).all()

        stored = {row.key: row.value for row in rows}
        try:
            location_id = int(stored.get(_LOCATION_KEY, ""))
            if location_id <= 0:
                location_id = None
        except (TypeError, ValueError):
            location_id = None

        search_text = stored.get(_SEARCH_KEY, "")
        if not isinstance(search_text, str):
            search_text = ""
        search_text = search_text[:500]

        genre_filter = stored.get(_GENRE_KEY) or None
        if genre_filter is not None:
            genre_filter = genre_filter[:200]

        active_tab = stored.get(_TAB_KEY, "tracks")
        if active_tab not in _VALID_TABS:
            active_tab = "tracks"

        return MusicBrowseState(
            location_id=location_id,
            search_text=search_text,
            genre_filter=genre_filter,
            active_tab=active_tab,
        )

    def save(self, state: MusicBrowseState) -> MusicBrowseState:
        """Validate and save the complete browsing context atomically."""

        self._validate(state)
        values = {
            _LOCATION_KEY: str(state.location_id) if state.location_id is not None else "",
            _SEARCH_KEY: state.search_text,
            _GENRE_KEY: state.genre_filter or "",
            _TAB_KEY: state.active_tab,
        }
        with self.database.session() as session:
            for key, value in values.items():
                row = session.get(AppSetting, key)
                if row is None:
                    session.add(AppSetting(key=key, value=value))
                else:
                    row.value = value
        return state

    def reset(self) -> MusicBrowseState:
        """Clear only Music browsing keys, preserving all other application settings."""

        with self.database.session() as session:
            for key in _STATE_KEYS:
                row = session.get(AppSetting, key)
                if row is not None:
                    session.delete(row)
        return MusicBrowseState()

    @staticmethod
    def _validate(state: MusicBrowseState) -> None:
        if not isinstance(state, MusicBrowseState):
            raise TypeError("state must be a MusicBrowseState")
        if (
            state.location_id is not None
            and (
                isinstance(state.location_id, bool)
                or not isinstance(state.location_id, int)
                or state.location_id <= 0
            )
        ):
            raise ValueError("location_id must be a positive integer or None")
        if not isinstance(state.search_text, str) or len(state.search_text) > 500:
            raise ValueError("search_text must be a string of at most 500 characters")
        if state.genre_filter is not None and (
            not isinstance(state.genre_filter, str)
            or len(state.genre_filter) > 200
        ):
            raise ValueError("genre_filter must be a string of at most 200 characters or None")
        if not isinstance(state.active_tab, str) or state.active_tab not in _VALID_TABS:
            raise ValueError(f"active_tab must be one of: {', '.join(sorted(_VALID_TABS))}")
