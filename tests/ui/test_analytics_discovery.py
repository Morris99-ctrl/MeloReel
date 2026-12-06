from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, ListeningSession, Track
from meloreel.ui.analytics.page import AnalyticsPage


class _PlaybackSpy:
    def __init__(self) -> None:
        self.tracks = []
        self.start_index = None
        self.preserve_order = False

    def play_queue(self, tracks, start_index=0, *, preserve_order=False) -> None:
        self.tracks = list(tracks)
        self.start_index = start_index
        self.preserve_order = preserve_order


@pytest.mark.ui
def test_analytics_discovery_filters_tracks_and_plays_selected_rows(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    playback = _PlaybackSpy()
    try:
        now = datetime.now(UTC)
        with database.session() as session:
            location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
            session.add(location)
            session.flush()
            recently_played = Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / "recent.mp3"),
                file_size=100,
                modified_at_ns=1,
                title="Recently Played",
            )
            never_played = Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / "never.mp3"),
                file_size=100,
                modified_at_ns=2,
                title="Never Played",
            )
            session.add_all([recently_played, never_played])
            session.flush()
            session.add(
                ListeningSession(
                    track_id=recently_played.id,
                    track_title=recently_played.title,
                    path_snapshot=recently_played.path,
                    started_at=now - timedelta(days=2),
                    ended_at=now - timedelta(days=2) + timedelta(seconds=120),
                    listened_seconds=120,
                    qualified_play=True,
                )
            )

        page = AnalyticsPage(database, playback_controller=playback)
        qtbot.addWidget(page)
        page.show()

        assert page.discovery_view_combo.currentData() == "recently_played"
        assert page.discovery_table.rowCount() == 1
        assert page.discovery_table.item(0, 0).text() == "Recently Played"

        never_index = page.discovery_view_combo.findData("never_played")
        page.discovery_view_combo.setCurrentIndex(never_index)
        assert page.discovery_table.rowCount() == 1
        assert page.discovery_table.item(0, 0).text() == "Never Played"

        recent_index = page.discovery_view_combo.findData("recently_played")
        page.discovery_view_combo.setCurrentIndex(recent_index)
        page.discovery_table.selectRow(0)
        assert page.play_discovery_button.isEnabled()
        page.play_discovery_button.click()
        assert len(playback.tracks) == 1
        assert playback.tracks[0].title == "Recently Played"
        assert playback.start_index == 0
        assert playback.preserve_order is True

        seven_day_index = page.discovery_period_combo.findData(7)
        page.discovery_period_combo.setCurrentIndex(seven_day_index)
        assert page.discovery_table.rowCount() == 1
        page.shutdown()
    finally:
        database.close()
