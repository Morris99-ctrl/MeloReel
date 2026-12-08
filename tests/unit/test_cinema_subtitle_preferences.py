from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from meloreel.cinema.subtitle_preferences import (
    CinemaSubtitleAppearancePreferences,
    CinemaSubtitleAppearancePreferencesService,
)
from meloreel.database.connection import Database
from meloreel.database.models.app_setting import AppSetting


def _make_service(
    path: Path,
) -> tuple[Database, CinemaSubtitleAppearancePreferencesService]:
    database = Database.from_path(path)
    database.initialize()
    return database, CinemaSubtitleAppearancePreferencesService(database)


def test_load_returns_defaults_for_new_database(tmp_path: Path) -> None:
    database, service = _make_service(tmp_path / "meloreel.db")
    try:
        assert service.load() == CinemaSubtitleAppearancePreferences()
    finally:
        database.close()


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    database, service = _make_service(tmp_path / "meloreel.db")
    expected = CinemaSubtitleAppearancePreferences(
        font_size_px=32,
        background_opacity_percent=35,
        position="top",
        text_color="#112233",
        background_color="#445566",
        outline_width_px=3,
        outline_color="#778899",
        shadow_strength_percent=88,
    )
    try:
        assert service.save(expected) == expected
        assert service.load() == expected
    finally:
        database.close()


def test_invalid_json_returns_defaults(tmp_path: Path) -> None:
    database, service = _make_service(tmp_path / "meloreel.db")
    try:
        with database.session() as session:
            session.add(
                AppSetting(
                    key="cinema.external_subtitle_appearance",
                    value="{not valid json",
                )
            )
        assert service.load() == CinemaSubtitleAppearancePreferences()
    finally:
        database.close()


def test_invalid_persisted_fields_fall_back_independently(tmp_path: Path) -> None:
    database, service = _make_service(tmp_path / "meloreel.db")
    try:
        with database.session() as session:
            session.add(
                AppSetting(
                    key="cinema.external_subtitle_appearance",
                    value=json.dumps(
                        {
                            "font_size_px": 12,
                            "background_opacity_percent": 45,
                            "position": "center",
                            "text_color": "yellow",
                            "background_color": "#123456",
                            "outline_width_px": 2,
                            "outline_color": "#ABCDEF",
                            "shadow_strength_percent": 95,
                        }
                    ),
                )
            )
        loaded = service.load()
        defaults = CinemaSubtitleAppearancePreferences()
        assert loaded.font_size_px == defaults.font_size_px
        assert loaded.background_opacity_percent == 45
        assert loaded.position == defaults.position
        assert loaded.text_color == defaults.text_color
        assert loaded.background_color == "#123456"
        assert loaded.outline_width_px == 2
        assert loaded.outline_color == "#ABCDEF"
        assert loaded.shadow_strength_percent == 95
    finally:
        database.close()


def test_reset_removes_only_the_subtitle_appearance_preference(
    tmp_path: Path,
) -> None:
    database, service = _make_service(tmp_path / "meloreel.db")
    try:
        service.save(CinemaSubtitleAppearancePreferences(font_size_px=30))
        with database.session() as session:
            session.add(AppSetting(key="custom.user.setting", value="preserve"))

        assert service.reset_to_defaults() == CinemaSubtitleAppearancePreferences()
        assert service.load() == CinemaSubtitleAppearancePreferences()
        with database.session() as session:
            assert session.get(
                AppSetting, "cinema.external_subtitle_appearance"
            ) is None
            custom = session.get(AppSetting, "custom.user.setting")
            assert custom is not None
            assert custom.value == "preserve"
    finally:
        database.close()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("font_size_px", 13),
        ("font_size_px", True),
        ("background_opacity_percent", 101),
        ("outline_width_px", -1),
        ("shadow_strength_percent", "50"),
        ("position", "center"),
        ("text_color", "white"),
        ("background_color", "#12345"),
        ("outline_color", None),
    ],
)
def test_save_rejects_invalid_preference_values(
    tmp_path: Path,
    field: str,
    value: object,
) -> None:
    database, service = _make_service(tmp_path / "meloreel.db")
    try:
        preferences = replace(
            CinemaSubtitleAppearancePreferences(),
            **{field: value},
        )
        with pytest.raises(ValueError, match=field):
            service.save(preferences)
    finally:
        database.close()
