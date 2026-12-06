from __future__ import annotations

from pathlib import Path

import pytest

from meloreel.database.connection import Database
from meloreel.database.models import Artist, LibraryLocation, Track
from meloreel.music.playlists import PlaylistService
from meloreel.music.smart_playlists import SmartPlaylistRule, SmartPlaylistService
from meloreel.ui.music.library_page import MusicLibraryPage


def _create_library(
    database: Database,
    music_directory: Path,
    titles: list[str],
) -> list[int]:
    music_directory.mkdir(parents=True, exist_ok=True)
    track_ids: list[int] = []
    with database.session() as session:
        location = LibraryLocation(
            path=str(music_directory),
            media_type="music",
        )
        artist = Artist(name="Ambient Signal", name_key="ambient signal")
        session.add_all([location, artist])
        session.flush()

        for index, title in enumerate(titles, start=1):
            track = Track(
                library_location_id=location.id,
                path=str(music_directory / f"{index:04d}.mp3"),
                file_size=100 + index,
                modified_at_ns=index,
                title=title,
                artist_id=artist.id,
                duration_seconds=180.0 + index,
                codec="mp3",
                is_available=True,
            )
            session.add(track)
            session.flush()
            track_ids.append(int(track.id))
    return track_ids


def _smart_index(page: MusicLibraryPage, playlist_id: int) -> int:
    target = ("smart", playlist_id)
    return next(
        index
        for index in range(page.playlist_combo.count())
        if page.playlist_combo.itemData(index) == target
    )


@pytest.mark.ui
def test_smart_playlists_share_the_library_browser_and_remain_read_only(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    try:
        track_ids = _create_library(
            database,
            tmp_path / "music",
            ["Ambient One", "Ambient Two", "Jazz Interlude"],
        )
        manual_service = PlaylistService(database)
        manual_id = manual_service.create_playlist("Manual Favorites")
        manual_service.add_tracks(manual_id, [track_ids[2]])

        smart_service = SmartPlaylistService(database)
        smart_id = smart_service.create_smart_playlist(
            "Ambient Collection",
            [SmartPlaylistRule("title", "contains", "ambient")],
            description="Tracks for a quiet evening.",
        )

        page = MusicLibraryPage(database, tmp_path / "artwork")
        qtbot.addWidget(page)

        manual_index = page.playlist_combo.findData(manual_id)
        smart_index = _smart_index(page, smart_id)
        assert manual_index > 0
        assert smart_index > manual_index
        assert "[Smart] Ambient Collection" in page.playlist_combo.itemText(smart_index)
        assert "(2)" in page.playlist_combo.itemText(smart_index)

        page.playlist_combo.setCurrentIndex(smart_index)
        page.browse_tabs.setCurrentIndex(page._playlist_tab_index)

        assert page.playlist_tracks_table.rowCount() == 2
        assert page.browse_tabs.tabText(page._playlist_tab_index) == "Smart (2)"
        assert "read only" in page.playlist_tracks_hint_label.text().casefold()
        assert "quiet evening" in page.playlist_description_label.text().casefold()
        assert page.play_playlist_button.isEnabled()
        assert not page.add_to_playlist_button.isEnabled()
        assert not page.export_playlist_button.isEnabled()
        assert not page.delete_playlist_button.isEnabled()
        assert not page.rename_playlist_button.isEnabled()
        assert not page.edit_playlist_description_button.isEnabled()

        page.playlist_tracks_table.selectRow(0)
        assert not page.remove_from_playlist_button.isEnabled()
        assert not page.move_playlist_track_up_button.isEnabled()
        assert not page.move_playlist_track_down_button.isEnabled()

        played: dict[str, object] = {}

        def record_queue(tracks, start_index=0, *, preserve_order=False) -> None:
            played["tracks"] = list(tracks)
            played["start_index"] = start_index
            played["preserve_order"] = preserve_order

        monkeypatch.setattr(page.playback_controller, "play_queue", record_queue)
        page.play_playlist_button.click()
        assert {track.id for track in played["tracks"]} == set(track_ids[:2])
        assert played["start_index"] == 0
        assert played["preserve_order"] is True

        # Refreshing the library re-evaluates the saved rules and updates both
        # the selector's live count and the read-only browser.
        with database.session() as session:
            location = session.query(LibraryLocation).one()
            artist = session.query(Artist).one()
            session.add(
                Track(
                    library_location_id=location.id,
                    path=str(tmp_path / "music" / "new-ambient.mp3"),
                    file_size=500,
                    modified_at_ns=10,
                    title="Ambient Three",
                    artist_id=artist.id,
                    duration_seconds=210.0,
                    codec="mp3",
                    is_available=True,
                )
            )

        page._refresh_library_views()
        refreshed_index = _smart_index(page, smart_id)
        assert page.playlist_combo.currentData() == ("smart", smart_id)
        assert "(3)" in page.playlist_combo.itemText(refreshed_index)
        assert page.playlist_tracks_table.rowCount() == 3
        assert page.browse_tabs.tabText(page._playlist_tab_index) == "Smart (3)"

        # The existing manual playlist still has exactly its original membership.
        assert [track.id for track in manual_service.list_tracks(manual_id)] == [track_ids[2]]
        page.shutdown()
    finally:
        database.close()


@pytest.mark.ui
def test_smart_playlist_preview_is_capped_but_playback_queues_every_match(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    try:
        titles = [f"Ambient Track {index:04d}" for index in range(502)]
        _create_library(database, tmp_path / "music", titles)
        smart_service = SmartPlaylistService(database)
        smart_id = smart_service.create_smart_playlist(
            "All Ambient",
            [SmartPlaylistRule("title", "contains", "ambient track")],
        )

        page = MusicLibraryPage(database, tmp_path / "artwork")
        qtbot.addWidget(page)
        page.playlist_combo.setCurrentIndex(_smart_index(page, smart_id))

        assert page.playlist_tracks_table.rowCount() == 500
        assert page.browse_tabs.tabText(page._playlist_tab_index) == "Smart (502)"
        assert "first 500 of 502" in page.playlist_tracks_hint_label.text().casefold()

        played: dict[str, object] = {}

        def record_queue(tracks, start_index=0, *, preserve_order=False) -> None:
            played["tracks"] = list(tracks)
            played["start_index"] = start_index
            played["preserve_order"] = preserve_order

        monkeypatch.setattr(page.playback_controller, "play_queue", record_queue)
        page.play_playlist_button.click()

        assert len(played["tracks"]) == 502
        assert played["start_index"] == 0
        assert played["preserve_order"] is True
        page.shutdown()
    finally:
        database.close()


@pytest.mark.ui
def test_manual_playlist_editing_actions_remain_available_after_smart_integration(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    try:
        track_ids = _create_library(database, tmp_path / "music", ["One", "Two"])
        manual_service = PlaylistService(database)
        manual_id = manual_service.create_playlist("Manual Mix")
        manual_service.add_tracks(manual_id, track_ids)

        smart_service = SmartPlaylistService(database)
        smart_service.create_smart_playlist(
            "Smart Mix",
            [SmartPlaylistRule("title", "is_set")],
        )

        page = MusicLibraryPage(database, tmp_path / "artwork")
        qtbot.addWidget(page)
        page.playlist_combo.setCurrentIndex(page.playlist_combo.findData(manual_id))

        assert page.playlist_tracks_table.rowCount() == 2
        assert page.play_playlist_button.isEnabled()
        assert page.add_to_playlist_button.isEnabled()
        assert page.export_playlist_button.isEnabled()
        assert page.delete_playlist_button.isEnabled()
        assert page.rename_playlist_button.isEnabled()
        assert page.edit_playlist_description_button.isEnabled()

        page.playlist_tracks_table.selectRow(0)
        assert page.remove_from_playlist_button.isEnabled()
        page.shutdown()
    finally:
        database.close()
