from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Track
from meloreel.music.playlist_backup import read_playlist_backup
from meloreel.music.playlists import PlaylistService
from meloreel.ui.music.library_page import MusicLibraryPage


@pytest.mark.ui
def test_music_library_can_back_up_and_restore_without_overwriting_playlists(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    music_directory = tmp_path / "music"
    music_directory.mkdir()
    track_ids: list[int] = []
    with database.session() as session:
        location = LibraryLocation(path=str(music_directory), media_type="music")
        session.add(location)
        session.flush()
        for index, title in enumerate(("First Song", "Second Song"), start=1):
            track = Track(
                library_location_id=location.id,
                path=str(music_directory / f"{index}.mp3"),
                file_size=100,
                modified_at_ns=index,
                title=title,
            )
            session.add(track)
            session.flush()
            track_ids.append(track.id)

    playlist_service = PlaylistService(database)
    playlist_id = playlist_service.create_playlist(
        "Night Drive",
        "Saved before moving the library.",
    )
    playlist_service.add_tracks(playlist_id, [track_ids[1], track_ids[0]])
    with database.session() as session:
        unavailable = session.get(Track, track_ids[1])
        assert unavailable is not None
        unavailable.is_available = False

    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    backup_path = tmp_path / "backups" / "night-drive.melo.json"
    messages: list[str] = []
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *_args, **_kwargs: (str(backup_path), "MeloReel playlist backup (*.melo.json)"),
    )
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda _parent, _title, message: messages.append(message),
    )
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _parent, _title, message: messages.append(f"WARNING: {message}"),
    )

    assert page.backup_playlists_button.isEnabled()
    page.backup_playlists_button.click()

    assert backup_path.is_file()
    backup = read_playlist_backup(backup_path)
    assert backup.playlists[0].name == "Night Drive"
    assert backup.playlists[0].description == "Saved before moving the library."
    assert [track.path for track in backup.playlists[0].tracks] == [
        str(music_directory / "2.mp3"),
        str(music_directory / "1.mp3"),
    ]
    assert "unavailable" in messages[0].casefold()

    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        lambda *_args, **_kwargs: (str(backup_path), "MeloReel playlist backup (*.melo.json)"),
    )

    assert page.restore_playlists_button.isEnabled()
    page.restore_playlists_button.click()

    restored = [
        item for item in playlist_service.list_playlists()
        if item.name == "Night Drive (Restored)"
    ]
    assert len(restored) == 1
    assert restored[0].track_count == 2
    assert playlist_service.list_export_tracks(restored[0].id)[0].is_available is False
    restored_playlists = playlist_service.list_playlists()
    assert [(item.name, item.track_count) for item in restored_playlists] == [
        ("Night Drive", 2),
        ("Night Drive (Restored)", 2),
    ]
    original = next(item for item in playlist_service.create_backup_snapshot() if item.name == "Night Drive")
    assert original.description == "Saved before moving the library."
    assert "Restored 1 playlist" in messages[-1]
    database.close()
