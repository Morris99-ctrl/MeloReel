"""Validated, database-backed application preferences."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select

from meloreel.database.connection import Database
from meloreel.database.models.app_setting import AppSetting


START_PAGES = ("Home", "Music", "Cinema", "Analytics")
DEFAULT_START_PAGE = "Home"
DEFAULT_VOLUME_PERCENT = 70

_START_PAGE_KEY = "application.start_page"
_VOLUME_KEY = "playback.default_volume_percent"


@dataclass(frozen=True, slots=True)
class AppPreferences:
    """User-facing preferences supported by the current application shell."""

    start_page: str = DEFAULT_START_PAGE
    default_volume_percent: int = DEFAULT_VOLUME_PERCENT


class AppPreferencesService:
    """Load and validate preferences stored in the existing ``app_settings`` table."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def load(self) -> AppPreferences:
        """Return stored preferences, safely falling back when values are invalid."""

        with self.database.session() as session:
            rows = session.scalars(
                select(AppSetting).where(
                    AppSetting.key.in_((_START_PAGE_KEY, _VOLUME_KEY))
                )
            ).all()
        stored = {row.key: row.value for row in rows}
        start_page = stored.get(_START_PAGE_KEY, DEFAULT_START_PAGE)
        if start_page not in START_PAGES:
            start_page = DEFAULT_START_PAGE

        try:
            volume = int(stored.get(_VOLUME_KEY, str(DEFAULT_VOLUME_PERCENT)))
        except (TypeError, ValueError):
            volume = DEFAULT_VOLUME_PERCENT
        if not 0 <= volume <= 100:
            volume = DEFAULT_VOLUME_PERCENT

        return AppPreferences(
            start_page=start_page,
            default_volume_percent=volume,
        )

    def save(self, preferences: AppPreferences) -> AppPreferences:
        """Validate and persist a complete preference snapshot."""

        self._validate(preferences)
        values = {
            _START_PAGE_KEY: preferences.start_page,
            _VOLUME_KEY: str(preferences.default_volume_percent),
        }
        with self.database.session() as session:
            for key, value in values.items():
                row = session.get(AppSetting, key)
                if row is None:
                    session.add(AppSetting(key=key, value=value))
                else:
                    row.value = value
        return preferences

    def reset_to_defaults(self) -> AppPreferences:
        """Remove the supported preference keys and return application defaults."""

        with self.database.session() as session:
            for key in (_START_PAGE_KEY, _VOLUME_KEY):
                row = session.get(AppSetting, key)
                if row is not None:
                    session.delete(row)
        return AppPreferences()

    @staticmethod
    def _validate(preferences: AppPreferences) -> None:
        if preferences.start_page not in START_PAGES:
            raise ValueError(
                f"start_page must be one of: {', '.join(START_PAGES)}"
            )
        if (
            isinstance(preferences.default_volume_percent, bool)
            or not isinstance(preferences.default_volume_percent, int)
            or not 0 <= preferences.default_volume_percent <= 100
        ):
            raise ValueError("default_volume_percent must be an integer from 0 to 100")
