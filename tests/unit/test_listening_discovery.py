from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from meloreel.analytics.service import ListeningAnalyticsService
from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, ListeningSession, Track


def _database_with_tracks(tmp_path: Path) -> tuple[Database, list[int]]:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    track_ids: list[int] = []
    with database.session() as session:
        location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
        session.add(location)
        session.flush()
        for index, title in enumerate(
            ("Older Favourite", "Recent Favourite", "Unplayed Track"),
            start=1,
        ):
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


def _record_session(
    database: Database,
    track_id: int,
    *,
    started_at: datetime,
    listened_seconds: float,
    qualified_play: bool,
) -> None:
    with database.session() as session:
        session.add(
            ListeningSession(
                track_id=track_id,
                track_title=f"Track {track_id}",
                path_snapshot=f"/music/{track_id}.mp3",
                started_at=started_at,
                listened_seconds=listened_seconds,
                qualified_play=qualified_play,
                ended_at=started_at + timedelta(seconds=listened_seconds),
            )
        )


def test_track_insights_rank_recent_most_least_and_never_played(
    tmp_path: Path,
) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = ListeningAnalyticsService(database)
    now = datetime.now(UTC)
    try:
        _record_session(
            database,
            track_ids[0],
            started_at=now - timedelta(days=40),
            listened_seconds=260,
            qualified_play=True,
        )
        _record_session(
            database,
            track_ids[0],
            started_at=now - timedelta(days=35),
            listened_seconds=240,
            qualified_play=True,
        )
        _record_session(
            database,
            track_ids[1],
            started_at=now - timedelta(days=2),
            listened_seconds=150,
            qualified_play=True,
        )

        most_played = service.track_insights(view="most_played")
        assert [item.track.id for item in most_played] == track_ids[:2]
        assert [item.play_count for item in most_played] == [2, 1]
        assert most_played[0].listened_seconds == 500
        assert most_played[0].session_count == 2

        least_played = service.track_insights(view="least_played")
        assert [item.track.id for item in least_played] == [track_ids[1], track_ids[0]]

        recently_played = service.track_insights(view="recently_played")
        assert [item.track.id for item in recently_played] == [track_ids[1], track_ids[0]]
        assert recently_played[0].last_played_at is not None
        assert recently_played[0].last_played_at.tzinfo is not None

        never_played = service.track_insights(view="never_played")
        assert [item.track.id for item in never_played] == [track_ids[2]]

        most_listened = service.track_insights(view="most_listened")
        assert [item.track.id for item in most_listened] == [track_ids[0], track_ids[1]]
    finally:
        database.close()


def test_track_insights_date_window_filters_aggregates_without_hiding_library_tracks(
    tmp_path: Path,
) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = ListeningAnalyticsService(database)
    now = datetime.now(UTC)
    try:
        _record_session(
            database,
            track_ids[0],
            started_at=now - timedelta(days=40),
            listened_seconds=90,
            qualified_play=True,
        )
        _record_session(
            database,
            track_ids[1],
            started_at=now - timedelta(days=2),
            listened_seconds=120,
            qualified_play=True,
        )

        recent = service.track_insights(
            view="recently_played",
            played_since=now - timedelta(days=7),
        )
        assert [item.track.id for item in recent] == [track_ids[1]]

        not_played_recently = service.track_insights(
            view="never_played",
            played_since=now - timedelta(days=7),
        )
        assert {item.track.id for item in not_played_recently} == {
            track_ids[0],
            track_ids[2],
        }
        assert all(item.play_count == 0 for item in not_played_recently)
    finally:
        database.close()


def test_track_insights_reject_invalid_view_limit_and_date_range(tmp_path: Path) -> None:
    database, _track_ids = _database_with_tracks(tmp_path)
    service = ListeningAnalyticsService(database)
    now = datetime.now(UTC)
    try:
        with pytest.raises(ValueError, match="Unsupported listening discovery view"):
            service.track_insights(view="unknown")
        with pytest.raises(ValueError, match="between 1 and 500"):
            service.track_insights(limit=0)
        with pytest.raises(ValueError, match="end after it starts"):
            service.track_insights(
                played_since=now,
                played_before=now - timedelta(days=1),
            )
    finally:
        database.close()
