from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from meloreel.database.connection import Database
from meloreel.database.models import (
    Album,
    Artist,
    Genre,
    LibraryLocation,
    ListeningSession,
    SmartPlaylist,
    Track,
    TrackGenre,
)
from meloreel.music.smart_playlists import SmartPlaylistRule, SmartPlaylistService


def _database_with_music(tmp_path: Path) -> tuple[Database, list[int]]:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    track_ids: list[int] = []
    with database.session() as session:
        location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
        session.add(location)
        artist_a = Artist(name="Ambient Signal", name_key="ambient signal")
        artist_b = Artist(name="The Jazz Room", name_key="the jazz room")
        session.add_all([artist_a, artist_b])
        session.flush()

        album_a = Album(
            title="Night Horizons",
            identity_key="ambient signal::night horizons",
            artist_id=artist_a.id,
            release_year=2024,
        )
        album_b = Album(
            title="Sunday Sessions",
            identity_key="the jazz room::sunday sessions",
            artist_id=artist_b.id,
            release_year=2020,
        )
        session.add_all([album_a, album_b])
        session.flush()
        electronic = Genre(name="Electronic", name_key="electronic")
        jazz = Genre(name="Jazz", name_key="jazz")
        session.add_all([electronic, jazz])
        session.flush()

        tracks = [
            Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / "night.mp3"),
                file_size=100,
                modified_at_ns=1,
                title="Night Drive",
                artist_id=artist_a.id,
                album_id=album_a.id,
                duration_seconds=240.0,
                release_year=2024,
                bitrate_kbps=320.0,
                codec="mp3",
                is_lossless=False,
            ),
            Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / "ambient.flac"),
                file_size=200,
                modified_at_ns=2,
                title="Ambient Bloom",
                artist_id=artist_a.id,
                album_id=album_a.id,
                duration_seconds=360.0,
                release_year=2024,
                bitrate_kbps=900.0,
                codec="flac",
                is_lossless=True,
            ),
            Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / "jazz.mp3"),
                file_size=300,
                modified_at_ns=3,
                title="Sunday Morning",
                artist_id=artist_b.id,
                album_id=album_b.id,
                duration_seconds=180.0,
                release_year=2020,
                bitrate_kbps=256.0,
                codec="mp3",
                is_lossless=False,
            ),
        ]
        session.add_all(tracks)
        session.flush()
        track_ids = [track.id for track in tracks]
        session.add_all(
            [
                TrackGenre(track_id=track_ids[0], genre_id=electronic.id),
                TrackGenre(track_id=track_ids[1], genre_id=electronic.id),
                TrackGenre(track_id=track_ids[2], genre_id=jazz.id),
            ]
        )
    return database, track_ids


def test_smart_playlist_supports_and_rules_and_metadata_filters(tmp_path: Path) -> None:
    database, track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    try:
        preview = service.preview_rules(
            [
                SmartPlaylistRule("artist", "contains", "ambient"),
                SmartPlaylistRule("genre", "equals", "electronic"),
                SmartPlaylistRule("duration", "greater_than", 200),
            ],
            match_all=True,
        )
        assert [track.id for track in preview.tracks] == [track_ids[1], track_ids[0]]
        assert preview.total_count == 2
        assert preview.truncated is False

        year_preview = service.preview_rules(
            [SmartPlaylistRule("year", "between", (2023, 2025))]
        )
        assert [track.id for track in year_preview.tracks] == [track_ids[1], track_ids[0]]
    finally:
        database.close()


def test_smart_playlist_or_logic_and_available_track_filter(tmp_path: Path) -> None:
    database, track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    try:
        with database.session() as session:
            hidden = session.get(Track, track_ids[1])
            assert hidden is not None
            hidden.is_available = False

        preview = service.preview_rules(
            [
                SmartPlaylistRule("title", "contains", "night"),
                SmartPlaylistRule("codec", "equals", "flac"),
                SmartPlaylistRule("lossless", "is", True),
            ],
            match_all=False,
        )
        assert [track.id for track in preview.tracks] == [track_ids[0]]
        assert preview.total_count == 1
    finally:
        database.close()


def test_saved_smart_playlist_is_live_and_updates_without_membership_rows(
    tmp_path: Path,
) -> None:
    database, track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    try:
        playlist_id = service.create_smart_playlist(
            "Ambient Collection",
            [SmartPlaylistRule("artist", "contains", "ambient")],
            description="All tracks by Ambient Signal",
        )
        first_preview = service.preview_smart_playlist(playlist_id)
        assert first_preview.total_count == 2

        with database.session() as session:
            original = session.get(Track, track_ids[0])
            assert original is not None
            original.title = "Renamed Night Drive"
            another = Track(
                library_location_id=original.library_location_id,
                path=str(tmp_path / "music" / "new.mp3"),
                file_size=400,
                modified_at_ns=4,
                title="New Ambient Track",
                artist_id=original.artist_id,
                album_id=original.album_id,
                duration_seconds=210.0,
                codec="mp3",
                is_available=True,
            )
            session.add(another)

        second_preview = service.preview_smart_playlist(playlist_id)
        assert second_preview.total_count == 3
        assert {track.title for track in second_preview.tracks} == {
            "Renamed Night Drive",
            "Ambient Bloom",
            "New Ambient Track",
        }
        with database.session() as session:
            assert session.query(SmartPlaylist).count() == 1
            assert session.query(TrackGenre).count() == 3
    finally:
        database.close()


def test_smart_playlist_crud_normalizes_names_and_rejects_duplicates(
    tmp_path: Path,
) -> None:
    database, _track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    rules = [SmartPlaylistRule("title", "contains", "night")]
    try:
        first_id = service.create_smart_playlist("  Night   Drive ", rules)
        second_id = service.create_smart_playlist(
            "Jazz Picks",
            [SmartPlaylistRule("genre", "equals", "jazz")],
            match_all=False,
        )
        assert [item.name for item in service.list_smart_playlists()] == [
            "Jazz Picks",
            "Night Drive",
        ]
        with pytest.raises(ValueError, match="already exists"):
            service.create_smart_playlist("night drive", rules)
        with pytest.raises(ValueError, match="already exists"):
            service.update_smart_playlist(second_id, "NIGHT DRIVE", rules)

        assert service.update_smart_playlist(
            first_id,
            "After Dark",
            [SmartPlaylistRule("title", "starts_with", "night")],
            description="Late listening",
        )
        updated = service.get_smart_playlist(first_id)
        assert updated is not None
        assert updated.name == "After Dark"
        assert updated.description == "Late listening"
        assert updated.rules[0] == SmartPlaylistRule("title", "starts_with", "night")
        assert service.delete_smart_playlist(second_id) is True
        assert service.delete_smart_playlist(second_id) is False
        assert service.get_smart_playlist(999999) is None
    finally:
        database.close()


@pytest.mark.parametrize(
    "rule, message",
    [
        (SmartPlaylistRule("unknown", "contains", "x"), "Unsupported"),
        (SmartPlaylistRule("artist", "greater_than", "x"), "Unsupported"),
        (SmartPlaylistRule("duration", "between", (300, 100)), "lower end"),
        (SmartPlaylistRule("year", "equals", 2024.5), "whole number"),
        (SmartPlaylistRule("title", "contains", "   "), "value is required"),
        (SmartPlaylistRule("lossless", "is", "yes"), "Choose true or false"),
    ],
)
def test_smart_playlist_rejects_invalid_rules(
    tmp_path: Path,
    rule: SmartPlaylistRule,
    message: str,
) -> None:
    database, _track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    try:
        with pytest.raises(ValueError, match=message):
            service.create_smart_playlist("Invalid", [rule])
    finally:
        database.close()


def test_smart_playlist_preview_reports_truncation_and_rejects_bad_limits(
    tmp_path: Path,
) -> None:
    database, _track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    try:
        preview = service.preview_rules(
            [SmartPlaylistRule("title", "is_set")],
            limit=1,
        )
        assert preview.total_count == 3
        assert len(preview.tracks) == 1
        assert preview.truncated is True

        complete = service.preview_rules(
            [SmartPlaylistRule("title", "is_set")],
            limit=None,
        )
        assert complete.total_count == 3
        assert len(complete.tracks) == 3
        assert complete.truncated is False

        with pytest.raises(ValueError, match="between 1 and 5,000"):
            service.preview_rules([SmartPlaylistRule("title", "is_set")], limit=0)
    finally:
        database.close()



def test_smart_playlist_supports_minimum_rule_matching_and_saved_result_options(
    tmp_path: Path,
) -> None:
    database, track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    rules = [
        SmartPlaylistRule("artist", "contains", "ambient"),
        SmartPlaylistRule("title", "contains", "night"),
        SmartPlaylistRule("lossless", "is", True),
    ]
    try:
        playlist_id = service.create_smart_playlist(
            "Two Rule Match",
            rules,
            minimum_matches=2,
            sort_by="title",
            sort_descending=True,
            result_limit=1,
        )
        summary = service.get_smart_playlist(playlist_id)
        assert summary is not None
        assert summary.minimum_matches == 2
        assert summary.match_all is False
        assert summary.sort_by == "title"
        assert summary.sort_descending is True
        assert summary.result_limit == 1

        preview = service.preview_smart_playlist(playlist_id, limit=None)
        assert preview.total_count == 2
        assert [track.id for track in preview.tracks] == [track_ids[0]]
        assert preview.truncated is True

        assert service.update_smart_playlist(
            playlist_id,
            "Two Rule Match",
            rules,
            minimum_matches=3,
            sort_by="year",
            sort_descending=False,
            result_limit=None,
        )
        updated = service.get_smart_playlist(playlist_id)
        assert updated is not None
        assert updated.minimum_matches == 3
        assert updated.sort_by == "year"
        assert updated.sort_descending is False
        assert updated.result_limit is None
        assert service.preview_smart_playlist(playlist_id).total_count == 0
    finally:
        database.close()


def test_smart_playlist_sorting_supports_metadata_listening_and_random_modes(
    tmp_path: Path,
) -> None:
    database, track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    try:
        with database.session() as session:
            track_by_id = {
                track.id: track
                for track in session.query(Track).filter(Track.id.in_(track_ids)).all()
            }
            session.add_all(
                [
                    ListeningSession(
                        track_id=track_ids[0],
                        track_title=track_by_id[track_ids[0]].title,
                        artist_name="Ambient Signal",
                        album_title="Night Horizons",
                        path_snapshot=track_by_id[track_ids[0]].path,
                        started_at=datetime(2026, 1, 1, tzinfo=UTC),
                        listened_seconds=120.0,
                        qualified_play=True,
                    ),
                    ListeningSession(
                        track_id=track_ids[1],
                        track_title=track_by_id[track_ids[1]].title,
                        artist_name="Ambient Signal",
                        album_title="Night Horizons",
                        path_snapshot=track_by_id[track_ids[1]].path,
                        started_at=datetime(2026, 1, 2, tzinfo=UTC),
                        listened_seconds=240.0,
                        qualified_play=True,
                    ),
                    ListeningSession(
                        track_id=track_ids[1],
                        track_title=track_by_id[track_ids[1]].title,
                        artist_name="Ambient Signal",
                        album_title="Night Horizons",
                        path_snapshot=track_by_id[track_ids[1]].path,
                        started_at=datetime(2026, 1, 3, tzinfo=UTC),
                        listened_seconds=180.0,
                        qualified_play=True,
                    ),
                ]
            )

        rules = [SmartPlaylistRule("title", "is_set")]
        by_year = service.preview_rules(
            rules,
            sort_by="year",
            sort_descending=True,
            limit=None,
        )
        assert [track.id for track in by_year.tracks] == [
            track_ids[1],
            track_ids[0],
            track_ids[2],
        ]

        by_play_count = service.preview_rules(
            rules,
            sort_by="play_count",
            sort_descending=True,
            limit=None,
        )
        assert [track.id for track in by_play_count.tracks] == [
            track_ids[1],
            track_ids[0],
            track_ids[2],
        ]

        random_preview = service.preview_rules(
            rules,
            sort_by="random",
            result_limit=2,
            limit=None,
        )
        assert random_preview.total_count == 3
        assert len(random_preview.tracks) == 2
        assert {track.id for track in random_preview.tracks}.issubset(set(track_ids))
        assert random_preview.truncated is True
    finally:
        database.close()


def test_smart_playlist_reads_existing_version_one_definitions(tmp_path: Path) -> None:
    database, _track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    try:
        playlist_id = service.create_smart_playlist(
            "Legacy Definition",
            [SmartPlaylistRule("title", "contains", "night")],
        )
        with database.session() as session:
            row = session.get(SmartPlaylist, playlist_id)
            assert row is not None
            row.rules_json = (
                '{"version":1,"rules":['
                '{"field":"title","operator":"contains","value":"night"}]}'
            )

        summary = service.get_smart_playlist(playlist_id)
        assert summary is not None
        assert summary.rules == (SmartPlaylistRule("title", "contains", "night"),)
        assert summary.minimum_matches is None
        assert summary.sort_by == "title"
        assert summary.sort_descending is False
        assert summary.result_limit is None
        assert service.preview_smart_playlist(playlist_id).total_count == 1
    finally:
        database.close()


@pytest.mark.parametrize(
    "options, message",
    [
        ({"sort_by": "unsupported"}, "sort field"),
        ({"sort_descending": "yes"}, "sort direction"),
        ({"result_limit": 0}, "result limit"),
        ({"result_limit": 5001}, "result limit"),
        ({"minimum_matches": 2}, "Minimum matching rules"),
    ],
)
def test_smart_playlist_rejects_invalid_advanced_options(
    tmp_path: Path,
    options: dict[str, object],
    message: str,
) -> None:
    database, _track_ids = _database_with_music(tmp_path)
    service = SmartPlaylistService(database)
    try:
        with pytest.raises(ValueError, match=message):
            service.create_smart_playlist(
                "Invalid Options",
                [SmartPlaylistRule("title", "is_set")],
                **options,
            )
    finally:
        database.close()
