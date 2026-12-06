from __future__ import annotations

from pathlib import Path

import pytest

from meloreel.database.connection import Database
from meloreel.database.models import Artist, LibraryLocation, Track
from meloreel.music.smart_playlists import SmartPlaylistService
from meloreel.ui.music.smart_playlist_dialog import SmartPlaylistDialog


class _PlaybackRecorder:
    def __init__(self) -> None:
        self.tracks = []
        self.preserve_order = None

    def play_queue(self, tracks, *, preserve_order=False) -> None:
        self.tracks = list(tracks)
        self.preserve_order = preserve_order


def _add_track(database: Database, tmp_path: Path, title: str, path_name: str) -> int:
    with database.session() as session:
        location = session.query(LibraryLocation).one()
        artist = session.query(Artist).filter_by(name_key="ambient signal").one_or_none()
        if artist is None:
            artist = Artist(name="Ambient Signal", name_key="ambient signal")
            session.add(artist)
            session.flush()
        track = Track(
            library_location_id=location.id,
            path=str(tmp_path / "music" / path_name),
            file_size=100,
            modified_at_ns=1,
            title=title,
            artist_id=artist.id,
            is_available=True,
        )
        session.add(track)
        session.flush()
        return track.id


@pytest.mark.ui
def test_smart_playlist_dialog_previews_saves_and_plays_live_matches(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    with database.session() as session:
        session.add(LibraryLocation(path=str(music_dir), media_type="music"))
        session.flush()
    first_track_id = _add_track(database, tmp_path, "Ambient Horizons", "first.mp3")

    service = SmartPlaylistService(database)
    playback = _PlaybackRecorder()
    dialog = SmartPlaylistDialog(service, playback)
    qtbot.addWidget(dialog)

    dialog.name_edit.setText("Ambient Picks")
    rule_row = dialog.rule_rows[0]
    rule_row.field_combo.setCurrentIndex(rule_row.field_combo.findData("artist"))
    rule_row.operator_combo.setCurrentIndex(
        rule_row.operator_combo.findData("contains")
    )
    rule_row.value_edit.setText("ambient")

    dialog.preview_button.click()
    assert dialog.preview_table.rowCount() == 1
    assert dialog.preview_count_label.text() == "1 matching track(s)"
    assert dialog.play_button.isEnabled()

    dialog.save_button.click()
    saved = service.list_smart_playlists()
    assert len(saved) == 1
    assert saved[0].name == "Ambient Picks"
    assert dialog.saved_combo.currentData() == saved[0].id

    second_track_id = _add_track(database, tmp_path, "Ambient Afterglow", "second.mp3")
    dialog.preview_button.click()
    assert dialog.preview_table.rowCount() == 2
    assert dialog.preview_count_label.text() == "2 matching track(s)"

    dialog.play_button.click()
    assert {track.id for track in playback.tracks} == {first_track_id, second_track_id}
    assert playback.preserve_order is True
    database.close()



@pytest.mark.ui
def test_smart_playlist_dialog_persists_sorting_and_result_limit(
    qtbot,
    tmp_path: Path,
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    with database.session() as session:
        session.add(LibraryLocation(path=str(music_dir), media_type="music"))
        session.flush()
    alpha_id = _add_track(database, tmp_path, "Ambient Alpha", "alpha.mp3")
    zulu_id = _add_track(database, tmp_path, "Ambient Zulu", "zulu.mp3")

    service = SmartPlaylistService(database)
    playback = _PlaybackRecorder()
    dialog = SmartPlaylistDialog(service, playback)
    qtbot.addWidget(dialog)

    dialog.name_edit.setText("Limited Ambient")
    rule = dialog.rule_rows[0]
    rule.field_combo.setCurrentIndex(rule.field_combo.findData("title"))
    rule.operator_combo.setCurrentIndex(rule.operator_combo.findData("contains"))
    rule.value_edit.setText("ambient")
    dialog.sort_combo.setCurrentIndex(dialog.sort_combo.findData("title"))
    dialog.sort_direction_combo.setCurrentIndex(
        dialog.sort_direction_combo.findData(True)
    )
    dialog.limit_results_checkbox.setChecked(True)
    dialog.result_limit_spin.setValue(1)

    dialog.preview_button.click()
    assert dialog.preview_table.rowCount() == 1
    assert dialog.preview_table.item(0, 0).text() == "Ambient Zulu"
    assert "showing the first 1" in dialog.preview_count_label.text()

    dialog.save_button.click()
    summary = service.list_smart_playlists()[0]
    assert summary.sort_by == "title"
    assert summary.sort_descending is True
    assert summary.result_limit == 1

    # Reopening the saved definition restores its advanced settings.
    dialog.saved_combo.setCurrentIndex(dialog.saved_combo.findData(summary.id))
    assert dialog.sort_combo.currentData() == "title"
    assert dialog.sort_direction_combo.currentData() is True
    assert dialog.limit_results_checkbox.isChecked()
    assert dialog.result_limit_spin.value() == 1

    dialog.play_button.click()
    assert [track.id for track in playback.tracks] == [zulu_id]
    assert playback.preserve_order is True
    assert alpha_id != zulu_id
    database.close()
