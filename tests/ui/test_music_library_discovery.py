from pathlib import Path

import pytest

from meloreel.database.connection import Database
from meloreel.music.library import TrackListItem
from meloreel.ui.music.library_page import MusicLibraryPage


def _track(
    track_id: int,
    title: str,
    artist: str,
    album: str,
    genres: str,
) -> TrackListItem:
    return TrackListItem(
        id=track_id,
        title=title,
        artist=artist,
        album=album,
        genres=genres,
        duration_seconds=180.0,
        path=f"C:/Music/{title}.mp3",
        artwork_path=None,
        mime_type="audio/mpeg",
        codec="mp3",
    )


@pytest.mark.ui
def test_music_search_matches_metadata_and_updates_visible_queue(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    page._populate_tracks(
        [
            _track(1, "Midnight Drive", "Aurora", "Neon City", "Electronic, Synthwave"),
            _track(2, "Quiet River", "Harbor", "Ambient Works", "Ambient"),
            _track(3, "Untitled Recording", "Unknown Artist", "Unknown Album", ""),
        ]
    )

    assert page.tracks_table.rowCount() == 3
    assert page.track_count_label.text() == "Showing 3 of 3 tracks"

    page.search_edit.setText("AURORA")
    assert page.tracks_table.rowCount() == 1
    assert page.tracks_table.item(0, 0).text() == "Midnight Drive"
    assert [track.id for track in page._visible_tracks()] == [1]
    assert page.track_count_label.text() == "Showing 1 of 3 tracks"

    page.search_edit.setText("neon city")
    assert page.tracks_table.rowCount() == 1
    assert page.tracks_table.item(0, 0).text() == "Midnight Drive"

    page.search_edit.setText("no matching track")
    assert page.tracks_table.rowCount() == 0
    assert page.track_count_label.text() == "Showing 0 of 3 tracks"

    page.search_edit.clear()
    assert page.tracks_table.rowCount() == 3
    database.close()


@pytest.mark.ui
def test_music_genre_filter_supports_multiple_and_unclassified_genres(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    page._populate_tracks(
        [
            _track(1, "Midnight Drive", "Aurora", "Neon City", "Electronic, Synthwave"),
            _track(2, "Quiet River", "Harbor", "Ambient Works", "Ambient"),
            _track(3, "Untitled Recording", "Unknown Artist", "Unknown Album", ""),
        ]
    )

    page.genre_filter_combo.setCurrentIndex(page.genre_filter_combo.findData("Electronic"))
    assert page.tracks_table.rowCount() == 1
    assert page.tracks_table.item(0, 0).text() == "Midnight Drive"

    page.genre_filter_combo.setCurrentIndex(
        page.genre_filter_combo.findData("__unclassified__")
    )
    assert page.tracks_table.rowCount() == 1
    assert page.tracks_table.item(0, 0).text() == "Untitled Recording"

    page.search_edit.setText("recording")
    assert page.tracks_table.rowCount() == 1
    assert page.track_count_label.text() == "Showing 1 of 3 tracks"

    page.genre_filter_combo.setCurrentIndex(page.genre_filter_combo.findData(None))
    assert page.tracks_table.rowCount() == 1
    database.close()
