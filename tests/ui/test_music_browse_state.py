from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation
from meloreel.ui.music.library_page import MusicLibraryPage


@pytest.mark.ui
def test_music_browser_restores_location_search_genre_and_tab(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    first_folder = tmp_path / "first-music"
    second_folder = tmp_path / "second-music"
    first_folder.mkdir()
    second_folder.mkdir()
    with database.session() as session:
        session.add_all(
            [
                LibraryLocation(path=str(first_folder), media_type="music"),
                LibraryLocation(path=str(second_folder), media_type="music"),
            ]
        )

    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    second_index = page.location_combo.findText(str(second_folder))
    assert second_index >= 0
    page.location_combo.setCurrentIndex(second_index)
    page.search_edit.setText("synthwave")
    page.genre_filter_combo.setCurrentIndex(
        page.genre_filter_combo.findData("__unclassified__")
    )
    page.browse_tabs.setCurrentIndex(page._artists_tab_index)
    page.shutdown()

    restored = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(restored)
    assert restored.location_combo.currentText() == str(second_folder)
    assert restored.search_edit.text() == "synthwave"
    assert restored.genre_filter_combo.currentData() == "__unclassified__"
    assert restored.browse_tabs.currentIndex() == restored._artists_tab_index
    restored.shutdown()
    database.close()


@pytest.mark.ui
def test_reset_filters_restores_full_tracks_view(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    from meloreel.music.library import TrackListItem

    page._populate_tracks(
        [
            TrackListItem(
                id=1,
                title="Midnight Drive",
                artist="Aurora",
                album="Neon City",
                genres="Electronic",
                duration_seconds=180.0,
                path="C:/Music/Midnight Drive.mp3",
                artwork_path=None,
                mime_type="audio/mpeg",
                codec="mp3",
                album_artist="Aurora",
                release_year=2024,
            )
        ]
    )
    page.search_edit.setText("does not exist")
    assert page.tracks_table.rowCount() == 0
    page.reset_filters_button.click()

    assert page.search_edit.text() == ""
    assert page.genre_filter_combo.currentData() is None
    assert page.tracks_table.rowCount() == 1
    assert page.browse_tabs.currentIndex() == page._tracks_tab_index
    assert page._visible_tracks()[0].id == 1
    page.shutdown()
    database.close()


@pytest.mark.ui
def test_music_page_precomputes_search_and_genre_indexes(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    from meloreel.music.library import TrackListItem

    page._populate_tracks(
        [
            TrackListItem(
                id=7,
                title="Midnight Drive",
                artist="Aurora",
                album="Neon City",
                genres="Electronic, Synthwave",
                duration_seconds=180.0,
                path="C:/Music/Midnight Drive.mp3",
                artwork_path=None,
                mime_type="audio/mpeg",
                codec="mp3",
                album_artist="Aurora",
                release_year=2024,
            )
        ]
    )
    assert "midnight drive aurora neon city" in page._search_index_by_id[7]
    assert page._genre_keys_by_id[7] == frozenset({"Electronic", "Synthwave"})
    page.shutdown()
    database.close()
