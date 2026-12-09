from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QTableWidgetItem, QToolButton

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
    assert page.relocate_folder_button.text() == "Relocate Folder"
    assert not page.relocate_folder_button.isEnabled()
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
def test_music_workspace_uses_compact_contextual_command_menus(
    qtbot, tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()

    assert isinstance(page.library_tools_button, QToolButton)
    assert isinstance(page.genre_ai_button, QToolButton)
    assert [action.text() for action in page.library_tools_menu.actions()] == [
        "Relocate Folder",
        "Audit Library",
        "Refresh Library",
    ]
    assert page.install_genre_model_action.text() == page.install_genre_model_button.text()
    assert page.classify_missing_genres_action.text() == "Classify Missing Genres"
    assert page.relocate_folder_button.isHidden()
    assert page.audit_button.isHidden()
    assert page.refresh_button.isHidden()
    assert page.install_genre_model_button.isHidden()
    assert page.classify_genres_button.isHidden()
    assert page.add_to_queue_button.isVisible()
    assert page.play_next_button.isVisible()
    assert page.rename_playlist_button.isHidden()

    page._sync_library_tools_menu()
    page._sync_genre_ai_menu()
    assert not page.relocate_folder_action.isEnabled()
    assert not page.classify_missing_genres_action.isEnabled()

    invoked = []
    page.refresh_button.clicked.connect(lambda: invoked.append("refresh"))
    page.refresh_library_action.trigger()
    page.install_genre_model_button.clicked.connect(
        lambda: invoked.append("genre-setup")
    )
    page.install_genre_model_action.trigger()
    assert invoked == ["refresh", "genre-setup"]

    page.browse_tabs.setCurrentIndex(page._playlist_tab_index)
    assert page.rename_playlist_button.isVisible()
    assert page.import_playlist_button.isVisible()
    page.browse_tabs.setCurrentIndex(page._tracks_tab_index)
    assert page.rename_playlist_button.isHidden()

    page.shutdown()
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


@pytest.mark.ui
def test_album_and_artist_collections_support_queue_insertion(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    page.show()

    tracks = [
        TrackListItem(
            id=102,
            title="Second Track",
            artist="Collection Artist",
            album="Collection Album",
            genres="",
            duration_seconds=180.0,
            path=str(tmp_path / "second.mp3"),
            artwork_path=None,
            mime_type="audio/mpeg",
            codec="mp3",
            album_artist="Collection Artist",
            release_year=2020,
            track_number=2,
        ),
        TrackListItem(
            id=101,
            title="First Track",
            artist="Collection Artist",
            album="Collection Album",
            genres="",
            duration_seconds=180.0,
            path=str(tmp_path / "first.mp3"),
            artwork_path=None,
            mime_type="audio/mpeg",
            codec="mp3",
            album_artist="Collection Artist",
            release_year=2020,
            track_number=1,
        ),
    ]
    page._all_tracks = tracks
    page._tracks_by_id = {track.id: track for track in tracks}
    page.playback_controller.queue.set_tracks([tracks[0]])
    calls = []
    page.playback_controller.enqueue_tracks = (
        lambda added_tracks, *, play_next=False: calls.append(
            ([track.id for track in added_tracks], play_next)
        ) or len(added_tracks)
    )

    try:
        page.albums_table.setRowCount(1)
        album_item = QTableWidgetItem("Collection Album")
        album_item.setData(
            Qt.ItemDataRole.UserRole,
            ("collection artist", "collection album"),
        )
        page.albums_table.setItem(0, 0, album_item)
        page.albums_table.selectRow(0)
        qtbot.waitUntil(lambda: page.add_album_to_queue_button.isEnabled())
        assert page.play_album_next_button.isEnabled()

        page._add_selected_album_to_queue()
        page._play_selected_album_next()

        page.artists_table.setRowCount(1)
        artist_item = QTableWidgetItem("Collection Artist")
        artist_item.setData(Qt.ItemDataRole.UserRole, "collection artist")
        page.artists_table.setItem(0, 0, artist_item)
        page.artists_table.selectRow(0)
        qtbot.waitUntil(lambda: page.add_artist_to_queue_button.isEnabled())
        assert page.play_artist_next_button.isEnabled()

        page._add_selected_artist_to_queue()
        page._play_selected_artist_next()

        expected_order = [101, 102]
        assert calls == [
            (expected_order, False),
            (expected_order, True),
            (expected_order, False),
            (expected_order, True),
        ]
        assert "play next." in page.status_label.text()
    finally:
        page.close()
        database.close()

@pytest.mark.ui
def test_relocate_music_folder_updates_the_registered_root(
    qtbot, tmp_path: Path, monkeypatch,
) -> None:
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    old_root = tmp_path / "MusicBefore"
    old_root.mkdir()
    new_root = tmp_path / "MusicAfter"
    new_root.mkdir()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    location_id = page.service.add_location(old_root)
    page._refresh_locations(preferred_id=location_id)
    page.show()

    monkeypatch.setattr(
        QFileDialog, "getExistingDirectory", lambda *args: str(new_root)
    )
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *args: QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda *args: QMessageBox.StandardButton.Ok,
    )

    try:
        assert page.relocate_folder_button.isEnabled()
        page.relocate_folder_button.click()

        assert page.location_combo.currentData() == location_id
        assert page.location_combo.currentText() == str(new_root.resolve())
        assert "0 of 0 indexed track(s)" in page.status_label.text()
    finally:
        page.shutdown()
        database.close()

