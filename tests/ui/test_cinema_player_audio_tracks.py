from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtMultimedia import QMediaMetaData

from meloreel.cinema.library import MovieListItem
from meloreel.database.connection import Database
from meloreel.ui.cinema.player_dialog import MoviePlayerDialog


class FakeAudioTrackMetadata:
    def __init__(
        self,
        language: str = "",
        codec: str | None = None,
        bitrate: int = 0,
    ) -> None:
        self.language = language
        self.codec = codec
        self.bitrate = bitrate

    def stringValue(self, key):
        if key == QMediaMetaData.Key.Language:
            return self.language
        return ""

    def value(self, key):
        if key == QMediaMetaData.Key.AudioCodec:
            return self.codec
        if key == QMediaMetaData.Key.AudioBitRate:
            return self.bitrate
        return None


def _create_dialog(qtbot, tmp_path: Path) -> tuple[Database, MoviePlayerDialog]:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    movie = MovieListItem(
        id=1,
        title="Sample Film",
        year=2024,
        runtime_seconds=5400.0,
        genres=("Drama",),
        path=str(tmp_path / "missing-film.mkv"),
        poster_path=None,
        overview=None,
        last_position_seconds=0.0,
        is_watched=False,
        is_watchlisted=False,
        user_rating=None,
        is_available=False,
    )
    dialog = MoviePlayerDialog(database, movie)
    qtbot.addWidget(dialog)
    return database, dialog


@pytest.mark.ui
def test_movie_player_dialog_shows_audio_language_codec_and_bitrate(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    selected: list[int] = []
    monkeypatch.setattr(
        dialog.controller,
        "set_embedded_audio_track",
        selected.append,
    )
    try:
        tracks = [
            FakeAudioTrackMetadata("English", "AAC", 192000),
            FakeAudioTrackMetadata("French", "AC3"),
        ]
        dialog._populate_audio_tracks(tracks)

        assert dialog.audio_combo.isEnabled()
        assert [
            dialog.audio_combo.itemText(index)
            for index in range(dialog.audio_combo.count())
        ] == [
            "Audio 1 · English · AAC · 192 kbps",
            "Audio 2 · French · AC3",
        ]
        assert dialog.audio_combo.currentData() == 0

        dialog.audio_combo.setCurrentIndex(1)
        assert selected == [1]
        assert "French" in dialog.status_label.text()

        dialog._populate_audio_tracks(tracks)
        assert dialog.audio_combo.currentData() == 1
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_movie_player_dialog_disables_audio_selector_when_no_tracks_exist(
    qtbot,
    tmp_path: Path,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    try:
        dialog._populate_audio_tracks([])

        assert dialog.audio_combo.count() == 1
        assert dialog.audio_combo.currentText() == "No audio tracks available"
        assert dialog.audio_combo.currentData() is None
        assert not dialog.audio_combo.isEnabled()
    finally:
        dialog.close()
        database.close()
