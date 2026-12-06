from pathlib import Path

import pytest

from meloreel.core.browse_state import MusicBrowseState, MusicBrowseStateService
from meloreel.database.connection import Database
from meloreel.database.models.app_setting import AppSetting


def make_service(path: Path) -> tuple[Database, MusicBrowseStateService]:
    database = Database.from_path(path)
    database.initialize()
    return database, MusicBrowseStateService(database)


def test_load_returns_defaults_for_a_new_database(tmp_path: Path) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        assert service.load() == MusicBrowseState()
    finally:
        database.close()


def test_save_and_load_round_trip_preserves_other_settings(tmp_path: Path) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    expected = MusicBrowseState(
        location_id=27,
        search_text="  synthwave mix  ",
        genre_filter="Electronic",
        active_tab="albums",
    )
    try:
        with database.session() as session:
            session.add(AppSetting(key="custom.user.setting", value="keep me"))
        assert service.save(expected) == expected
        assert service.load() == expected

        with database.session() as session:
            custom = session.get(AppSetting, "custom.user.setting")
            assert custom is not None
            assert custom.value == "keep me"
    finally:
        database.close()


def test_reset_removes_only_music_browse_keys(tmp_path: Path) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        service.save(
            MusicBrowseState(
                location_id=4,
                search_text="ambient",
                genre_filter="Ambient",
                active_tab="artists",
            )
        )
        with database.session() as session:
            session.add(AppSetting(key="application.start_page", value="Music"))

        assert service.reset() == MusicBrowseState()
        assert service.load() == MusicBrowseState()
        with database.session() as session:
            assert session.get(AppSetting, "application.start_page").value == "Music"
    finally:
        database.close()


def test_load_safely_ignores_invalid_location_and_tab_and_bounds_text(
    tmp_path: Path,
) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        with database.session() as session:
            session.add_all(
                [
                    AppSetting(key="music.browse.location_id", value="not-an-id"),
                    AppSetting(key="music.browse.search", value="x" * 700),
                    AppSetting(key="music.browse.genre", value="g" * 250),
                    AppSetting(key="music.browse.tab", value="unknown"),
                ]
            )

        state = service.load()
        assert state.location_id is None
        assert state.search_text == "x" * 500
        assert state.genre_filter == "g" * 200
        assert state.active_tab == "tracks"
    finally:
        database.close()


@pytest.mark.parametrize(
    ("state", "message"),
    [
        (MusicBrowseState(location_id=0), "location_id"),
        (MusicBrowseState(location_id=True), "location_id"),
        (MusicBrowseState(search_text="x" * 501), "search_text"),
        (MusicBrowseState(genre_filter="g" * 201), "genre_filter"),
        (MusicBrowseState(active_tab="settings"), "active_tab"),
    ],
)
def test_save_rejects_invalid_browse_state(
    tmp_path: Path,
    state: MusicBrowseState,
    message: str,
) -> None:
    database, service = make_service(tmp_path / "meloreel.db")
    try:
        with pytest.raises(ValueError, match=message):
            service.save(state)
    finally:
        database.close()
