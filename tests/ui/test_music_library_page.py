from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QTableWidgetItem

from meloreel.database.connection import Database
from meloreel.music.library import TrackListItem
from meloreel.ui.music.library_page import MusicLibraryPage


@pytest.mark.ui
def test_music_library_page_exposes_add_folder_and_scan_controls(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()

    assert isinstance(page.add_folder_button, QPushButton)
    assert page.add_folder_button.text() == "+ Add Music Folder"
    assert page.scan_button.text() == "Scan Selected"
    assert page.tracks_table.columnCount() == 6
    assert page.browse_tabs.count() == 4
    assert page.browse_tabs.tabText(page._playlist_tab_index) == "Playlist (0)"
    assert not page.rename_playlist_button.isEnabled()
    assert page.albums_table.columnCount() == 4
    assert page.artists_table.columnCount() == 3
    assert page.play_button.text() == "▶  Play Selected"
    assert page.add_to_queue_button.text() == "Add to Queue"
    assert page.play_next_button.text() == "Play Next"
    assert not page.add_to_queue_button.isEnabled()
    assert not page.play_next_button.isEnabled()
    assert page.playlist_combo.count() == 1
    assert page.manage_smart_playlists_button.text() == "Smart Playlists"
    assert page.manage_smart_playlists_button.isEnabled()
    assert page.location_combo.count() == 0
    assert page.install_genre_model_button.objectName() == "installGenreModelButton"
    assert page.classify_genres_button.objectName() == "classifyMissingGenresButton"
    assert not page.classify_genres_button.isEnabled()
    database.close()



@pytest.mark.ui
def test_selected_tracks_can_be_added_to_queue_or_inserted_next(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()

    track = TrackListItem(
        id=42,
        title="Queue Candidate",
        artist="Test Artist",
        album="Test Album",
        genres="",
        duration_seconds=180.0,
        path=str(tmp_path / "queue-candidate.mp3"),
        artwork_path=None,
        mime_type="audio/mpeg",
        codec="mp3",
    )
    page._tracks_by_id = {track.id: track}
    page.playback_controller.queue.set_tracks([track])
    page.tracks_table.setRowCount(1)
    item = QTableWidgetItem(track.title)
    item.setData(Qt.ItemDataRole.UserRole, track.id)
    page.tracks_table.setItem(0, 0, item)
    calls = []
    page.playback_controller.enqueue_tracks = (
        lambda tracks, *, play_next=False: calls.append(
            ([entry.id for entry in tracks], play_next)
        ) or len(tracks)
    )

    try:
        page.tracks_table.selectRow(0)
        qtbot.waitUntil(lambda: page.add_to_queue_button.isEnabled())
        assert page.play_next_button.isEnabled()

        qtbot.mouseClick(page.add_to_queue_button, Qt.MouseButton.LeftButton)
        qtbot.mouseClick(page.play_next_button, Qt.MouseButton.LeftButton)

        assert calls == [([42], False), ([42], True)]
        assert "Queued 1 track(s) to play next." in page.status_label.text()
    finally:
        page.close()
        database.close()
