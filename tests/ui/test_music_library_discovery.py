from pathlib import Path

import pytest
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFileDialog, QHeaderView, QMessageBox

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Track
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
    disc_number: int | None = None,
    track_number: int | None = None,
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
        disc_number=disc_number,
        track_number=track_number,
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

    assert page.browse_tabs.count() == 4
    assert page.artists_table.rowCount() == 3
    assert page.albums_table.rowCount() == 4
    assert page.collection_summary_label.text() == (
        "6 tracks  ·  3 artists  ·  4 albums  ·  4 genres"
    )
    assert page.browse_tabs.tabText(page._tracks_tab_index) == "Tracks (6)"
    assert page.browse_tabs.tabText(page._albums_tab_index) == "Albums (4)"
    assert page.browse_tabs.tabText(page._artists_tab_index) == "Artists (3)"
    assert page.albums_table.iconSize().width() == 64
    assert page.albums_table.rowHeight(0) == 76
    assert (
        page.tracks_table.horizontalHeader().sectionResizeMode(0)
        == QHeaderView.ResizeMode.Stretch
    )
    assert (
        page.albums_table.horizontalHeader().sectionResizeMode(1)
        == QHeaderView.ResizeMode.Stretch
    )
    assert (
        page.artists_table.horizontalHeader().sectionResizeMode(0)
        == QHeaderView.ResizeMode.Stretch
    )
    assert (
        page.tracks_table.horizontalHeader().sectionResizeMode(1)
        == QHeaderView.ResizeMode.Interactive
    )
    assert (
        page.albums_table.horizontalHeader().sectionResizeMode(2)
        == QHeaderView.ResizeMode.Fixed
    )
    assert (
        page.artists_table.horizontalHeader().sectionResizeMode(1)
        == QHeaderView.ResizeMode.Fixed
    )
    assert page.tracks_hint_label.text().startswith("Double click a track")
    assert page.albums_hint_label.text().startswith("Double click an album")
    assert page.artists_hint_label.text().startswith("Double click an artist")

    aurora_row = next(
        row for row in range(page.artists_table.rowCount())
        if page.artists_table.item(row, 0).text() == "Aurora"
    )
    page._browse_artist_row(aurora_row, 0)
    assert page.browse_tabs.currentIndex() == page._tracks_tab_index
    assert sorted(track.id for track in page._visible_tracks()) == [1, 2, 3]
    assert "Artist: Aurora" in page.track_count_label.text()
    assert page.browse_tabs.tabText(page._tracks_tab_index) == "Tracks (3)"
    assert page.clear_browse_filter_button.isEnabled()

    page._clear_browse_filter()
    neon_city_row = next(
        row for row in range(page.albums_table.rowCount())
        if page.albums_table.item(row, 0).text() == "Neon City"
    )
    page._browse_album_row(neon_city_row, 0)
    assert sorted(track.id for track in page._visible_tracks()) == [1, 2, 6]
    assert "Album: Neon City" in page.track_count_label.text()
    assert page.browse_tabs.tabText(page._tracks_tab_index) == "Tracks (3)"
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



@pytest.mark.ui
def test_music_browsers_show_helpful_empty_states_and_filtered_tab_counts(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    assert page.collection_summary_label.text() == (
        "0 tracks  ·  0 artists  ·  0 albums  ·  0 genres"
    )
    assert not page.tracks_empty_label.isHidden()
    assert not page.albums_empty_label.isHidden()
    assert not page.artists_empty_label.isHidden()
    assert "Add a music folder" in page.tracks_empty_label.text()
    assert "first music scan" in page.albums_empty_label.text()

    page._populate_tracks(
        [
            _track(1, "Midnight Drive", "Aurora", "Neon City", "Electronic"),
            _track(2, "Quiet River", "Harbor", "Ambient Works", "Ambient"),
        ]
    )
    assert page.browse_tabs.tabText(page._tracks_tab_index) == "Tracks (2)"
    assert page.browse_tabs.tabText(page._albums_tab_index) == "Albums (2)"
    assert page.browse_tabs.tabText(page._artists_tab_index) == "Artists (2)"
    assert page.tracks_empty_label.isHidden()
    assert page.albums_empty_label.isHidden()
    assert page.artists_empty_label.isHidden()

    page.search_edit.setText("no matching song")
    assert page.tracks_table.rowCount() == 0
    assert page.albums_table.rowCount() == 0
    assert page.artists_table.rowCount() == 0
    assert page.browse_tabs.tabText(page._tracks_tab_index) == "Tracks (0)"
    assert page.browse_tabs.tabText(page._albums_tab_index) == "Albums (0)"
    assert page.browse_tabs.tabText(page._artists_tab_index) == "Artists (0)"
    assert not page.tracks_empty_label.isHidden()
    assert not page.albums_empty_label.isHidden()
    assert not page.artists_empty_label.isHidden()
    assert page.tracks_empty_label.text() == "No tracks match the current filters."

    page.search_edit.clear()
    assert page.tracks_table.rowCount() == 2
    assert page.collection_summary_label.text() == (
        "2 tracks  ·  2 artists  ·  2 albums  ·  2 genres"
    )
    database.close()



class RecordingPlaybackController:
    def __init__(self) -> None:
        self.played_tracks: list[TrackListItem] = []
        self.start_index: int | None = None
        self.preserve_order = False

    def play_queue(
        self,
        tracks: list[TrackListItem],
        start_index: int = 0,
        *,
        preserve_order: bool = False,
    ) -> None:
        self.played_tracks = list(tracks)
        self.start_index = start_index
        self.preserve_order = preserve_order


@pytest.mark.ui
def test_album_actions_play_and_add_full_album_in_disc_track_order(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    playback = RecordingPlaybackController()
    page = MusicLibraryPage(
        database,
        tmp_path / "artwork",
        playback_controller=playback,
    )
    qtbot.addWidget(page)

    page._populate_tracks(
        [
            _track(
                10, "Zeta", "Aurora", "Neon City", "Electronic",
                disc_number=1, track_number=2,
            ),
            _track(
                11, "Alpha", "Aurora", "Neon City", "Ambient",
                disc_number=1, track_number=1,
            ),
            _track(
                12, "Second Disc", "Aurora", "Neon City", "Electronic",
                disc_number=2, track_number=1,
            ),
            _track(
                13, "Unnumbered", "Aurora", "Neon City", "Ambient",
                disc_number=2, track_number=None,
            ),
            _track(20, "Other Album", "Aurora", "Other Album", "Rock"),
        ]
    )

    # The page snapshot is intentionally in memory, but playlist insertion is
    # backed by SQLite. Seed matching rows so the real PlaylistService can validate
    # the track IDs instead of opening its user-facing error dialog.
    with database.session() as session:
        location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
        session.add(location)
        session.flush()
        for track in page._all_tracks:
            session.add(
                Track(
                    id=track.id,
                    library_location_id=location.id,
                    path=track.path,
                    file_size=1,
                    modified_at_ns=track.id,
                    title=track.title,
                    disc_number=track.disc_number,
                    track_number=track.track_number,
                )
            )

    playlist_id = page.playlist_service.create_playlist("Album Order")
    page._refresh_playlists()
    page.playlist_combo.setCurrentIndex(page.playlist_combo.findData(playlist_id))

    # The search makes only one track visible, but album actions must still use
    # the complete selected album rather than the narrowed result set.
    page.search_edit.setText("Zeta")
    assert page.albums_table.rowCount() == 1
    page.albums_table.selectRow(0)

    assert page.play_album_button.isEnabled()
    assert page.add_album_to_playlist_button.isEnabled()

    page.play_album_button.click()
    assert [track.id for track in playback.played_tracks] == [11, 10, 12, 13]
    assert playback.start_index == 0
    assert playback.preserve_order is True
    assert playback.played_tracks[0].title == "Alpha"

    page.add_album_to_playlist_button.click()
    playlist_tracks = page.playlist_service.list_tracks(playlist_id)
    assert [track.id for track in playlist_tracks] == [11, 10, 12, 13]
    assert [track.track_number for track in playlist_tracks] == [1, 2, 1, None]
    assert [track.disc_number for track in playlist_tracks] == [1, 1, 2, 2]
    assert "Added 4 track(s)" in page.status_label.text()

    # Adding the same album again is safe and does not create duplicates.
    page.add_album_to_playlist_button.click()
    assert [track.id for track in page.playlist_service.list_tracks(playlist_id)] == [
        11, 10, 12, 13
    ]
    assert "already in the selected playlist" in page.status_label.text()
    database.close()


@pytest.mark.ui
def test_album_actions_require_a_selected_album_and_playlist(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    assert not page.play_album_button.isEnabled()
    assert not page.add_album_to_playlist_button.isEnabled()

    page._populate_tracks(
        [_track(1, "Night Drive", "Aurora", "Neon City", "Electronic")]
    )
    assert not page.play_album_button.isEnabled()
    assert not page.add_album_to_playlist_button.isEnabled()

    page.albums_table.selectRow(0)
    assert page.play_album_button.isEnabled()
    assert not page.add_album_to_playlist_button.isEnabled()

    playlist_id = page.playlist_service.create_playlist("Road Trip")
    page._refresh_playlists()
    page.playlist_combo.setCurrentIndex(page.playlist_combo.findData(playlist_id))
    assert page.add_album_to_playlist_button.isEnabled()

    page.search_edit.setText("does not exist")
    assert page.albums_table.rowCount() == 0
    assert not page.play_album_button.isEnabled()
    assert not page.add_album_to_playlist_button.isEnabled()
    database.close()

@pytest.mark.ui
def test_artist_actions_play_and_add_full_collection_in_release_order(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    playback = RecordingPlaybackController()
    page = MusicLibraryPage(
        database,
        tmp_path / "artwork",
        playback_controller=playback,
    )
    qtbot.addWidget(page)

    page._populate_tracks(
        [
            _track(
                10, "Late Cut", "Aurora", "Neon City", "Electronic",
                release_year=2024, disc_number=1, track_number=2,
            ),
            _track(
                11, "Opening", "Aurora", "Neon City", "Electronic",
                release_year=2024, disc_number=1, track_number=1,
            ),
            _track(
                12, "Earlier Single", "Aurora", "After Hours", "Pop",
                release_year=2021, disc_number=1, track_number=1,
            ),
            _track(
                13, "Second Disc", "Aurora", "Neon City", "Electronic",
                release_year=2024, disc_number=2, track_number=1,
            ),
            _track(
                14, "Compilation Appearance", "Aurora", "Various Hits", "Pop",
                album_artist="Various Artists", release_year=2023,
                disc_number=1, track_number=10,
            ),
            _track(20, "Different Artist", "Harbor", "Ambient Works", "Ambient",
                   release_year=2020, disc_number=1, track_number=1),
        ]
    )

    # Artist actions use the in-memory catalogue, while playlist insertion validates
    # IDs against SQLite. Seed all tracks so the real playlist service is exercised.
    with database.session() as session:
        location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
        session.add(location)
        session.flush()
        for track in page._all_tracks:
            session.add(
                Track(
                    id=track.id,
                    library_location_id=location.id,
                    path=track.path,
                    file_size=1,
                    modified_at_ns=track.id,
                    title=track.title,
                    disc_number=track.disc_number,
                    track_number=track.track_number,
                )
            )

    playlist_id = page.playlist_service.create_playlist("Artist Order")
    page._refresh_playlists()
    page.playlist_combo.setCurrentIndex(page.playlist_combo.findData(playlist_id))

    # Search narrows the visible artist row to one matching track. Actions must
    # still use the complete collection belonging to that artist.
    page.search_edit.setText("Late Cut")
    assert page.artists_table.rowCount() == 1
    assert page.artists_table.item(0, 0).text() == "Aurora"
    page.artists_table.selectRow(0)

    assert page.play_artist_button.isEnabled()
    assert page.add_artist_to_playlist_button.isEnabled()

    expected_ids = [12, 14, 11, 10, 13]
    page.play_artist_button.click()
    assert [track.id for track in playback.played_tracks] == expected_ids
    assert playback.start_index == 0
    assert playback.preserve_order is True

    page.add_artist_to_playlist_button.click()
    playlist_tracks = page.playlist_service.list_tracks(playlist_id)
    assert [track.id for track in playlist_tracks] == expected_ids
    assert "Added 5 track(s)" in page.status_label.text()

    # Repeating the action should not create duplicate playlist entries.
    page.add_artist_to_playlist_button.click()
    assert [track.id for track in page.playlist_service.list_tracks(playlist_id)] == expected_ids
    assert "already in the selected playlist" in page.status_label.text()
    database.close()


@pytest.mark.ui
def test_artist_actions_require_a_selected_artist_and_playlist(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    assert not page.play_artist_button.isEnabled()
    assert not page.add_artist_to_playlist_button.isEnabled()

    page._populate_tracks(
        [_track(1, "Night Drive", "Aurora", "Neon City", "Electronic")]
    )
    assert not page.play_artist_button.isEnabled()
    assert not page.add_artist_to_playlist_button.isEnabled()

    page.artists_table.selectRow(0)
    assert page.play_artist_button.isEnabled()
    assert not page.add_artist_to_playlist_button.isEnabled()

    playlist_id = page.playlist_service.create_playlist("Road Trip")
    page._refresh_playlists()
    page.playlist_combo.setCurrentIndex(page.playlist_combo.findData(playlist_id))
    assert page.add_artist_to_playlist_button.isEnabled()

    page.search_edit.setText("does not exist")
    assert page.artists_table.rowCount() == 0
    assert not page.play_artist_button.isEnabled()
    assert not page.add_artist_to_playlist_button.isEnabled()
    database.close()


@pytest.mark.ui
def test_playlist_tab_browses_reorders_plays_and_removes_selected_tracks(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    track_ids: list[int] = []
    with database.session() as session:
        location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
        session.add(location)
        session.flush()
        for index, title in enumerate(("First Song", "Second Song", "Third Song"), start=1):
            track = Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / f"{index}.mp3"),
                file_size=100,
                modified_at_ns=index,
                title=title,
            )
            session.add(track)
            session.flush()
            track_ids.append(track.id)

    playback = RecordingPlaybackController()
    page = MusicLibraryPage(
        database,
        tmp_path / "artwork",
        playback_controller=playback,
    )
    qtbot.addWidget(page)
    playlist_id = page.playlist_service.create_playlist("Road Trip")
    page.playlist_service.add_tracks(playlist_id, [track_ids[1], track_ids[0], track_ids[2]])
    page._refresh_playlists()
    page.playlist_combo.setCurrentIndex(page.playlist_combo.findData(playlist_id))

    assert page.browse_tabs.count() == 4
    assert page.browse_tabs.tabText(page._playlist_tab_index) == "Playlist (3)"
    assert [page.playlist_tracks_table.item(row, 1).text() for row in range(3)] == [
        "Second Song", "First Song", "Third Song"
    ]
    assert not page.remove_from_playlist_button.isEnabled()
    assert page.play_playlist_button.isEnabled()
    assert not page.move_playlist_track_up_button.isEnabled()

    # Move the selected second item to the top of the playlist.
    page.playlist_tracks_table.selectRow(1)
    assert page.move_playlist_track_up_button.isEnabled()
    page.move_playlist_track_up_button.click()
    assert [track.id for track in page._playlist_tracks] == [
        track_ids[0], track_ids[1], track_ids[2]
    ]
    assert page.playlist_tracks_table.selectionModel().selectedRows()[0].row() == 0
    assert not page.move_playlist_track_up_button.isEnabled()

    # Double clicking a playlist item starts playback from its position.
    page._play_selected_playlist_row(1, 1)
    assert [track.id for track in playback.played_tracks] == track_ids
    assert playback.start_index == 1

    # Removal affects playlist membership only, never the underlying library track.
    page.playlist_tracks_table.clearSelection()
    page.playlist_tracks_table.selectRow(1)
    assert page.remove_from_playlist_button.isEnabled()
    page.remove_from_playlist_button.click()
    assert [track.id for track in page._playlist_tracks] == [track_ids[0], track_ids[2]]
    with database.session() as session:
        assert session.get(Track, track_ids[1]) is not None
    assert page.browse_tabs.tabText(page._playlist_tab_index) == "Playlist (2)"
    database.close()


@pytest.mark.ui
def test_playlist_can_be_renamed_without_losing_its_tracks(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    track_ids: list[int] = []
    with database.session() as session:
        location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
        session.add(location)
        session.flush()
        for index, title in enumerate(("First Song", "Second Song"), start=1):
            track = Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / f"{index}.mp3"),
                file_size=100,
                modified_at_ns=index,
                title=title,
            )
            session.add(track)
            session.flush()
            track_ids.append(track.id)

    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    playlist_id = page.playlist_service.create_playlist("Road Trip")
    page.playlist_service.add_tracks(playlist_id, [track_ids[1], track_ids[0]])
    page._refresh_playlists()
    page.playlist_combo.setCurrentIndex(page.playlist_combo.findData(playlist_id))

    assert page.rename_playlist_button.isEnabled()
    monkeypatch.setattr(
        "meloreel.ui.music.library_page.QInputDialog.getText",
        lambda *_args, **_kwargs: ("  Night   Drive Mix  ", True),
    )
    page.rename_playlist_button.click()

    assert page.playlist_combo.currentData() == playlist_id
    assert page.playlist_combo.currentText() == "Night Drive Mix  (2)"
    assert [track.id for track in page.playlist_service.list_tracks(playlist_id)] == [
        track_ids[1], track_ids[0]
    ]
    assert page.browse_tabs.tabText(page._playlist_tab_index) == "Playlist (2)"
    assert 'Playlist "Night Drive Mix" renamed.' == page.status_label.text()
    database.close()



@pytest.mark.ui
def test_playlist_import_and_export_round_trip_through_library_actions(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    track_ids: list[int] = []
    music_directory = tmp_path / "music"
    music_directory.mkdir()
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

    source = music_directory / "Imported Mix.m3u8"
    source.write_text(
        "#EXTM3U\n"
        "#EXTINF:180,Artist - Second Song\n"
        "2.mp3\n"
        "not-in-library.mp3\n"
        "2.mp3\n"
        "#EXTINF:200,Artist - First Song\n"
        "1.mp3\n",
        encoding="utf-8",
    )
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)

    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        lambda *_args, **_kwargs: (str(source), "M3U playlists (*.m3u *.m3u8)"),
    )
    monkeypatch.setattr(QMessageBox, "information", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args, **_kwargs: None)

    assert page.import_playlist_button.isEnabled()
    page.import_playlist_button.click()

    playlist_id = page.playlist_combo.currentData()
    assert playlist_id is not None
    assert page.playlist_combo.currentText() == "Imported Mix  (2)"
    assert [track.id for track in page.playlist_service.list_tracks(int(playlist_id))] == [
        track_ids[1],
        track_ids[0],
    ]
    assert "Added 2 track(s)" in page.status_label.text()
    assert "skipped 2 entry/entries" in page.status_label.text()
    assert page.export_playlist_button.isEnabled()

    destination = tmp_path / "exports" / "Imported Mix.m3u8"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *_args, **_kwargs: (
            str(destination),
            "M3U8 playlist (*.m3u8)",
        ),
    )
    page.export_playlist_button.click()

    assert destination.is_file()
    exported = destination.read_text(encoding="utf-8")
    assert exported.startswith("#EXTM3U\n")
    assert "Second Song" in exported
    assert "First Song" in exported
    assert page.status_label.text().startswith('Exported "Imported Mix" with 2 track path(s).')
    database.close()
