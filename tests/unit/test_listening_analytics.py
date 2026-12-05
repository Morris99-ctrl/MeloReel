from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select

from meloreel.analytics.recorder import ListeningSessionRecorder
from meloreel.analytics.service import ListeningAnalyticsService
from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, ListeningSession, Track
from meloreel.music.library import TrackListItem


def _database_with_tracks(tmp_path: Path) -> tuple[Database, list[TrackListItem]]:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    tracks: list[TrackListItem] = []
    with database.session() as session:
        location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
        session.add(location)
        session.flush()
        definitions = [
            ("Reason With Me", "Rudeboy", "Audio Art", "Afrobeats, R&B", 260.18),
            ("Young, Wild and Free", "Snoop Dogg", "Mac & Devin Go to High School", "Hip-Hop, Rap", 257.49),
            ("Short Intro", "Rudeboy", "Audio Art", "Afrobeats", 8.0),
        ]
        for index, (title, artist, album, genres, duration) in enumerate(definitions, start=1):
            row = Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / f"{index}.mp3"),
                file_size=1000 + index,
                modified_at_ns=index,
                title=title,
                duration_seconds=duration,
            )
            session.add(row)
            session.flush()
            tracks.append(
                TrackListItem(
                    id=row.id,
                    title=title,
                    artist=artist,
                    album=album,
                    genres=genres,
                    duration_seconds=duration,
                    path=row.path,
                    artwork_path=None,
                    mime_type="audio/mpeg",
                    codec="MP3",
                )
            )
    return database, tracks


def test_recorder_counts_playhead_progress_but_ignores_seek_jumps(tmp_path: Path) -> None:
    database, tracks = _database_with_tracks(tmp_path)
    recorder = ListeningSessionRecorder(ListeningAnalyticsService(database))
    try:
        recorder.start(tracks[0], position_ms=0, monotonic_now=0.0)
        assert recorder.sample(1000, 1.0) == 1.0
        assert recorder.sample(2000, 2.0) == 1.0
        # A 48-second jump during one second is a seek, not listening.
        assert recorder.sample(50000, 3.0) == 0.0
        assert recorder.sample(51000, 4.0) == 1.0
        recorder.pause(51000, 4.0)

        with database.session() as session:
            row = session.get(ListeningSession, recorder.session_id)
            assert row is not None
            assert row.listened_seconds == 3.0
            assert row.ended_at is None

        # Resuming the same track retains the same session and adds only new progress.
        session_id = recorder.session_id
        recorder.resume(51000, 10.0)
        recorder.sample(52000, 11.0)
        recorder.finish()

        with database.session() as session:
            row = session.get(ListeningSession, session_id)
            assert row is not None
            assert row.listened_seconds == 4.0
            assert row.ended_at is not None
            assert row.qualified_play is False
    finally:
        database.close()


def test_recorder_qualifies_a_normal_play_after_thirty_seconds(tmp_path: Path) -> None:
    database, tracks = _database_with_tracks(tmp_path)
    recorder = ListeningSessionRecorder(ListeningAnalyticsService(database))
    try:
        recorder.start(tracks[0], position_ms=0, monotonic_now=0.0)
        for second in range(1, 31):
            recorder.sample(second * 1000, float(second))
        recorder.finish()

        with database.session() as session:
            row = session.scalar(select(ListeningSession))
            assert row is not None
            assert row.listened_seconds == 30.0
            assert row.qualified_play is True
    finally:
        database.close()


def test_short_track_qualifies_after_half_its_duration(tmp_path: Path) -> None:
    database, tracks = _database_with_tracks(tmp_path)
    recorder = ListeningSessionRecorder(ListeningAnalyticsService(database))
    try:
        recorder.start(tracks[2], position_ms=0, monotonic_now=0.0)
        for second in range(1, 5):
            recorder.sample(second * 1000, float(second))
        recorder.finish()

        with database.session() as session:
            row = session.scalar(select(ListeningSession))
            assert row is not None
            assert row.listened_seconds == 4.0
            assert row.qualified_play is True
    finally:
        database.close()


def test_monthly_report_aggregates_tracks_artists_albums_genres_and_days(tmp_path: Path) -> None:
    database, tracks = _database_with_tracks(tmp_path)
    service = ListeningAnalyticsService(database)
    local_zone = ZoneInfo("Africa/Nairobi")
    try:
        session_one = service.start_session(
            tracks[0], started_at=datetime(2026, 12, 5, 9, 0, tzinfo=local_zone)
        )
        service.finish_session(
            session_one,
            listened_seconds=120.0,
            last_position_ms=120000,
            qualified_play=True,
            ended_at=datetime(2026, 12, 5, 9, 2, tzinfo=local_zone),
        )
        session_two = service.start_session(
            tracks[1], started_at=datetime(2026, 12, 6, 10, 0, tzinfo=local_zone)
        )
        service.finish_session(
            session_two,
            listened_seconds=180.0,
            last_position_ms=180000,
            qualified_play=True,
            ended_at=datetime(2026, 12, 6, 10, 3, tzinfo=local_zone),
        )

        report = service.monthly_report(2026, 12, local_timezone=local_zone)
        assert report.listened_seconds == 300.0
        assert report.qualified_plays == 2
        assert report.unique_tracks == 2
        assert report.unique_artists == 2
        assert report.top_tracks[0].label == "Young, Wild and Free"
        assert report.top_artists[0].label == "Snoop Dogg"
        assert report.top_albums[0].label == "Mac & Devin Go to High School"
        assert report.top_genres[0].label in {"Hip-Hop", "Rap"}
        assert report.daily[4].listened_seconds == 120.0
        assert report.daily[5].listened_seconds == 180.0
        assert len(report.daily) == 31
    finally:
        database.close()


def test_monthly_report_excludes_sessions_outside_local_month(tmp_path: Path) -> None:
    database, tracks = _database_with_tracks(tmp_path)
    service = ListeningAnalyticsService(database)
    local_zone = ZoneInfo("Africa/Nairobi")
    try:
        december_id = service.start_session(
            tracks[0], started_at=datetime(2026, 12, 1, 0, 0, tzinfo=local_zone)
        )
        service.finish_session(
            december_id,
            listened_seconds=60,
            last_position_ms=60000,
            qualified_play=True,
        )
        january_id = service.start_session(
            tracks[1], started_at=datetime(2027, 1, 1, 0, 0, tzinfo=local_zone)
        )
        service.finish_session(
            january_id,
            listened_seconds=90,
            last_position_ms=90000,
            qualified_play=True,
        )
        report = service.monthly_report(2026, 12, local_timezone=local_zone)
        assert report.listened_seconds == 60
        assert report.qualified_plays == 1
    finally:
        database.close()


def test_recover_interrupted_sessions_closes_open_rows(tmp_path: Path) -> None:
    database, tracks = _database_with_tracks(tmp_path)
    service = ListeningAnalyticsService(database)
    try:
        session_id = service.start_session(tracks[0])
        recovered_at = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
        assert service.recover_interrupted_sessions(recovered_at=recovered_at) == 1
        assert service.recover_interrupted_sessions(recovered_at=recovered_at) == 0

        with database.session() as session:
            row = session.get(ListeningSession, session_id)
            assert row is not None
            assert row.ended_at is not None
            assert row.listened_seconds == 0.0
    finally:
        database.close()


def test_unknown_genres_are_not_reported_as_a_genre(tmp_path: Path) -> None:
    database, tracks = _database_with_tracks(tmp_path)
    service = ListeningAnalyticsService(database)
    unknown_track = TrackListItem(
        id=tracks[0].id,
        title=tracks[0].title,
        artist=tracks[0].artist,
        album=tracks[0].album,
        genres="Unclassified",
        duration_seconds=tracks[0].duration_seconds,
        path=tracks[0].path,
        artwork_path=None,
        mime_type=None,
        codec=None,
    )
    try:
        session_id = service.start_session(
            unknown_track, started_at=datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
        )
        service.finish_session(
            session_id, listened_seconds=45, last_position_ms=45000, qualified_play=True
        )
        report = service.monthly_report(2026, 12, local_timezone=UTC)
        assert report.top_genres == ()
    finally:
        database.close()


def test_pause_preserves_last_saved_playhead_position(tmp_path: Path) -> None:
    database, tracks = _database_with_tracks(tmp_path)
    recorder = ListeningSessionRecorder(ListeningAnalyticsService(database))
    try:
        recorder.start(tracks[0], position_ms=0, monotonic_now=0.0)
        recorder.sample(1000, 1.0)
        recorder.pause(1000, 1.0)
        session_id = recorder.session_id
        recorder.finish()

        with database.session() as session:
            row = session.get(ListeningSession, session_id)
            assert row is not None
            assert row.last_position_ms == 1000
    finally:
        database.close()


def test_monthly_report_uses_local_midnight_boundaries(tmp_path: Path) -> None:
    database, tracks = _database_with_tracks(tmp_path)
    service = ListeningAnalyticsService(database)
    local_zone = ZoneInfo("Africa/Nairobi")
    try:
        # 00:30 in Nairobi is still the previous UTC date, but belongs to December locally.
        december_id = service.start_session(
            tracks[0], started_at=datetime(2026, 12, 1, 0, 30, tzinfo=local_zone)
        )
        service.finish_session(
            december_id, listened_seconds=75, last_position_ms=75000, qualified_play=True
        )
        # 23:59 in Nairobi on the previous day must remain in November.
        november_id = service.start_session(
            tracks[1], started_at=datetime(2026, 11, 30, 23, 59, tzinfo=local_zone)
        )
        service.finish_session(
            november_id, listened_seconds=95, last_position_ms=95000, qualified_play=True
        )
        report = service.monthly_report(2026, 12, local_timezone=local_zone)
        assert report.listened_seconds == 75
        assert report.qualified_plays == 1
        assert report.daily[0].listened_seconds == 75
    finally:
        database.close()
