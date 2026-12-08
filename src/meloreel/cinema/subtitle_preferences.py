"""Validated persistence for external Cinema subtitle appearance settings."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

from meloreel.database.connection import Database
from meloreel.database.models.app_setting import AppSetting


_SUBTITLE_APPEARANCE_KEY = "cinema.external_subtitle_appearance"
_ALLOWED_POSITIONS = frozenset({"bottom", "middle", "top"})
_COLOUR_PATTERN = re.compile(r"#[0-9A-Fa-f]{6}")


@dataclass(frozen=True, slots=True)
class CinemaSubtitleAppearancePreferences:
    """Appearance defaults applied to external SRT subtitles."""

    font_size_px: int = 22
    background_opacity_percent: int = 75
    position: str = "bottom"
    text_color: str = "#FFFFFF"
    background_color: str = "#000000"
    outline_width_px: int = 1
    outline_color: str = "#000000"
    shadow_strength_percent: int = 55


class CinemaSubtitleAppearancePreferencesService:
    """Load, validate and persist subtitle appearance in the existing settings table."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def load(self) -> CinemaSubtitleAppearancePreferences:
        """Load valid stored fields, falling back independently to safe defaults."""

        with self.database.session() as session:
            row = session.get(AppSetting, _SUBTITLE_APPEARANCE_KEY)

        if row is None:
            return CinemaSubtitleAppearancePreferences()
        try:
            stored = json.loads(row.value)
        except (TypeError, json.JSONDecodeError):
            return CinemaSubtitleAppearancePreferences()
        if not isinstance(stored, dict):
            return CinemaSubtitleAppearancePreferences()

        defaults = CinemaSubtitleAppearancePreferences()
        return CinemaSubtitleAppearancePreferences(
            font_size_px=_read_integer(
                stored.get("font_size_px"), defaults.font_size_px, 14, 36
            ),
            background_opacity_percent=_read_integer(
                stored.get("background_opacity_percent"),
                defaults.background_opacity_percent,
                0,
                100,
            ),
            position=_read_position(stored.get("position"), defaults.position),
            text_color=_read_colour(stored.get("text_color"), defaults.text_color),
            background_color=_read_colour(
                stored.get("background_color"), defaults.background_color
            ),
            outline_width_px=_read_integer(
                stored.get("outline_width_px"), defaults.outline_width_px, 0, 4
            ),
            outline_color=_read_colour(
                stored.get("outline_color"), defaults.outline_color
            ),
            shadow_strength_percent=_read_integer(
                stored.get("shadow_strength_percent"),
                defaults.shadow_strength_percent,
                0,
                100,
            ),
        )

    def save(
        self,
        preferences: CinemaSubtitleAppearancePreferences,
    ) -> CinemaSubtitleAppearancePreferences:
        """Validate and save a complete subtitle appearance preference snapshot."""

        _validate(preferences)
        values = asdict(preferences)
        for key in ("text_color", "background_color", "outline_color"):
            values[key] = values[key].upper()
        serialized = json.dumps(values, sort_keys=True, separators=(",", ":"))

        with self.database.session() as session:
            row = session.get(AppSetting, _SUBTITLE_APPEARANCE_KEY)
            if row is None:
                session.add(
                    AppSetting(key=_SUBTITLE_APPEARANCE_KEY, value=serialized)
                )
            else:
                row.value = serialized
        return CinemaSubtitleAppearancePreferences(**values)

    def reset_to_defaults(self) -> CinemaSubtitleAppearancePreferences:
        """Remove the stored style so future players use the built-in defaults."""

        with self.database.session() as session:
            row = session.get(AppSetting, _SUBTITLE_APPEARANCE_KEY)
            if row is not None:
                session.delete(row)
        return CinemaSubtitleAppearancePreferences()


def _read_integer(value: object, default: int, minimum: int, maximum: int) -> int:
    if type(value) is int and minimum <= value <= maximum:
        return value
    return default


def _read_position(value: object, default: str) -> str:
    if isinstance(value, str) and value in _ALLOWED_POSITIONS:
        return value
    return default


def _read_colour(value: object, default: str) -> str:
    if isinstance(value, str) and _COLOUR_PATTERN.fullmatch(value):
        return value.upper()
    return default


def _validate(preferences: CinemaSubtitleAppearancePreferences) -> None:
    if not isinstance(preferences, CinemaSubtitleAppearancePreferences):
        raise ValueError(
            "preferences must be a CinemaSubtitleAppearancePreferences instance"
        )
    for field, value, minimum, maximum in (
        ("font_size_px", preferences.font_size_px, 14, 36),
        (
            "background_opacity_percent",
            preferences.background_opacity_percent,
            0,
            100,
        ),
        ("outline_width_px", preferences.outline_width_px, 0, 4),
        ("shadow_strength_percent", preferences.shadow_strength_percent, 0, 100),
    ):
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f"{field} must be an integer from {minimum} to {maximum}")
    if (
        not isinstance(preferences.position, str)
        or preferences.position not in _ALLOWED_POSITIONS
    ):
        raise ValueError("position must be bottom, middle or top")
    for field, value in (
        ("text_color", preferences.text_color),
        ("background_color", preferences.background_color),
        ("outline_color", preferences.outline_color),
    ):
        if not isinstance(value, str) or not _COLOUR_PATTERN.fullmatch(value):
            raise ValueError(f"{field} must be a six-digit hexadecimal colour")
