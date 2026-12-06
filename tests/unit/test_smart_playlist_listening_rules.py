from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, ListeningSession, Track
from meloreel.music.smart_playlists import SmartPlaylistRule, SmartPlaylistService


def _database_with_tracks(tmp_path: Path) -> tuple[Database, list[int]]:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    track_ids: list[int] = []
    with database.session() as session:
        location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
        session.add(location)
        session.flush()
        for index, title in enumerate(("Old Favourite", "Recent Favourite", "No Plays"), start=1):
            track = Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / f"{index}.mp3"),
                file_size=1000 + index,
                modified_at_ns=index,
                title=title,
            )
            session.add(track)
            session.flush()
            track_ids.append(track.id)
    return database, track_ids


def _record(
    database: Database,
    track_id: int,
    *,
    days_ago: int,
    listened_seconds: float,
    qualified: bool = True,
) -> None:
    started = datetime.now(UTC) - timedelta(days=days_ago)
    with database.session() as session:
        session.add(
            ListeningSession(
                track_id=track_id,
                track_title=f"Track {track_id}",
                path_snapshot=f"/music/{track_id}.mp3",
                started_at=started,
                ended_at=started + timedelta(seconds=listened_seconds),
                listened_seconds=listened_seconds,
                qualified_play=qualified,
            )
        )


def test_smart_playlists_filter_by_play_count_listening_time_and_last_played(
    tmp_path: Path,
) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = SmartPlaylistService(database)
    try:
        _record(database, track_ids[0], days_ago=40, listened_seconds=260)
        _record(database, track_ids[0], days_ago=35, listened_seconds=240)
        _record(database, track_ids[1], days_ago=2, listened_seconds=150)

        frequent = service.preview_rules(
            [SmartPlaylistRule("play_count", "greater_than", 1)]
        )
        assert [track.id for track in frequent.tracks] == [track_ids[0]]

        long_listened = service.preview_rules(
            [SmartPlaylistRule("listened_time", "greater_than", 300)]
        )
        assert [track.id for track in long_listened.tracks] == [track_ids[0]]

        recently_played = service.preview_rules(
            [SmartPlaylistRule("last_played", "within_days", 7)]
        )
        assert [track.id for track in recently_played.tracks] == [track_ids[1]]

        not_recently_played = service.preview_rules(
            [SmartPlaylistRule("last_played", "older_than_days", 30)]
        )
        assert [track.id for track in not_recently_played.tracks] == [track_ids[0]]

        ever_played = service.preview_rules(
            [SmartPlaylistRule("last_played", "is_set")]
        )
        assert {track.id for track in ever_played.tracks} == set(track_ids[:2])

        never_qualified = service.preview_rules(
            [SmartPlaylistRule("play_count", "equals", 0)]
        )
        assert [track.id for track in never_qualified.tracks] == [track_ids[2]]
    finally:
        database.close()


def test_last_played_rules_require_a_positive_whole_day_count(tmp_path: Path) -> None:
    database, _track_ids = _database_with_tracks(tmp_path)
    service = SmartPlaylistService(database)
    try:
        with pytest.raises(ValueError, match="at least 1"):
            service.preview_rules(
                [SmartPlaylistRule("last_played", "within_days", 0)]
            )
        with pytest.raises(ValueError, match="whole number"):
            service.preview_rules(
                [SmartPlaylistRule("last_played", "older_than_days", 2.5)]
            )
    finally:
        database.close()
