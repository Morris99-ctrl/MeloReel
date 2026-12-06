from pathlib import Path

import pytest
from PySide6.QtGui import QPixmap

from meloreel.database.connection import Database
from meloreel.music.library import TrackListItem
from meloreel.ui.music.library_page import MusicLibraryPage


def _track(
    track_id: int,
    title: str,
    artist: str,
    album: str,
    genres: str,
    *,
    album_artist: str | None = None,
    release_year: int | None = None,
    artwork_path: str | None = None,
) -> TrackListItem:
    return TrackListItem(
        id=track_id,
        title=title,
        artist=artist,
        album=album,
        genres=genres,
        duration_seconds=180.0,
        path=f"C:/Music/{title}.mp3",
        artwork_path=artwork_path,
        mime_type="audio/mpeg",
        codec="mp3",
        album_artist=album_artist or artist,
        release_year=release_year,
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



@pytest.mark.ui
def test_artist_and_album_browsers_group_and_open_exact_track_collections(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    cover_path = tmp_path / "neon-city.png"
    assert QPixmap(32, 32).save(str(cover_path))

    page._populate_tracks(
        [
            _track(
                1, "Midnight Drive", "Aurora", "Neon City", "Electronic",
                release_year=2024, artwork_path=str(cover_path),
            ),
            _track(2, "City Lights", "Aurora", "Neon City", "Synthwave", release_year=2024),
            _track(3, "Late Night", "Aurora", "After Hours", "Pop", release_year=2021),
            _track(4, "Quiet River", "Harbor", "Ambient Works", "Ambient", release_year=2020),
            _track(5, "Open Water", "Harbor", "Live at Home", "Ambient", release_year=2025),
            _track(
                6, "Guest Feature", "Guest Vocalist", "Neon City", "Electronic",
                album_artist="Aurora", release_year=2024,
            ),
        ]
    )

    assert page.browse_tabs.count() == 3
    assert page.artists_table.rowCount() == 3
    assert page.albums_table.rowCount() == 4

    aurora_row = next(
        row for row in range(page.artists_table.rowCount())
        if page.artists_table.item(row, 0).text() == "Aurora"
    )
    page._browse_artist_row(aurora_row, 0)
    assert page.browse_tabs.currentIndex() == page._tracks_tab_index
    assert sorted(track.id for track in page._visible_tracks()) == [1, 2, 3]
    assert "Artist: Aurora" in page.track_count_label.text()
    assert page.clear_browse_filter_button.isEnabled()

    page._clear_browse_filter()
    neon_city_row = next(
        row for row in range(page.albums_table.rowCount())
        if page.albums_table.item(row, 0).text() == "Neon City"
    )
    page._browse_album_row(neon_city_row, 0)
    assert sorted(track.id for track in page._visible_tracks()) == [1, 2, 6]
    assert "Album: Neon City" in page.track_count_label.text()
    neon_city_item = page.albums_table.item(neon_city_row, 0)
    assert not neon_city_item.icon().isNull()

    page._clear_browse_filter()
    assert len(page._visible_tracks()) == 6
    assert not page.clear_browse_filter_button.isEnabled()
    database.close()


@pytest.mark.ui
def test_search_and_genre_filters_update_artist_and_album_browsers(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    page._populate_tracks(
        [
            _track(1, "Midnight Drive", "Aurora", "Neon City", "Electronic"),
            _track(2, "City Lights", "Aurora", "Neon City", "Synthwave"),
            _track(3, "Quiet River", "Harbor", "Ambient Works", "Ambient"),
        ]
    )

    page.search_edit.setText("harbor")
    assert page.artists_table.rowCount() == 1
    assert page.artists_table.item(0, 0).text() == "Harbor"
    assert page.albums_table.rowCount() == 1
    assert page.albums_table.item(0, 0).text() == "Ambient Works"

    page.search_edit.clear()
    page.genre_filter_combo.setCurrentIndex(
        page.genre_filter_combo.findData("Electronic")
    )
    assert page.artists_table.rowCount() == 1
    assert page.artists_table.item(0, 0).text() == "Aurora"
    assert page.albums_table.rowCount() == 1
    assert page.albums_table.item(0, 0).text() == "Neon City"
    database.close()
