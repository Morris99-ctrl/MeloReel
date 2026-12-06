from pathlib import Path

import pytest
from PySide6.QtWidgets import QPushButton

from meloreel.database.connection import Database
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
    assert page.playlist_combo.count() == 1
    assert page.manage_smart_playlists_button.text() == "Smart Playlists"
    assert page.manage_smart_playlists_button.isEnabled()
    assert page.location_combo.count() == 0
    assert page.install_genre_model_button.objectName() == "installGenreModelButton"
    assert page.classify_genres_button.objectName() == "classifyMissingGenresButton"
    assert not page.classify_genres_button.isEnabled()
    database.close()
