from __future__ import annotations

from pathlib import Path

import pytest

from meloreel.cinema.library import MovieListItem
from meloreel.database.connection import Database
from meloreel.ui.cinema.player_dialog import MoviePlayerDialog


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


def _write_subtitle(path: Path) -> None:
    path.write_text(
        "1\n00:00:01,000 --> 00:00:02,000\nHello there!\n",
        encoding="utf-8",
    )


@pytest.mark.ui
def test_external_subtitle_sync_delay_and_reset(qtbot, tmp_path: Path) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    try:
        assert not dialog.subtitle_offset_spin.isEnabled()
        assert not dialog.subtitle_sync_reset_button.isEnabled()

        dialog._load_external_subtitle(subtitle_path)

        assert dialog.subtitle_offset_spin.isEnabled()
        assert dialog.subtitle_offset_spin.value() == pytest.approx(0.0)
        assert not dialog.subtitle_sync_reset_button.isEnabled()

        dialog._refresh_external_subtitle(1000)
        assert not dialog.subtitle_overlay.isHidden()
        assert "Hello there!" in dialog.subtitle_overlay.text()

        dialog.subtitle_offset_spin.setValue(0.5)
        assert dialog._subtitle_offset_ms == 500
        assert "Subtitle delay: 0.50 s" == dialog.status_label.text()
        assert dialog.subtitle_sync_reset_button.isEnabled()
        assert dialog.subtitle_overlay.isHidden()

        dialog._refresh_external_subtitle(1500)
        assert not dialog.subtitle_overlay.isHidden()

        dialog.subtitle_sync_reset_button.click()
        assert dialog.subtitle_offset_spin.value() == pytest.approx(0.0)
        assert dialog._subtitle_offset_ms == 0
        assert not dialog.subtitle_sync_reset_button.isEnabled()
        dialog._refresh_external_subtitle(1000)
        assert not dialog.subtitle_overlay.isHidden()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_external_subtitle_sync_can_advance_subtitles(qtbot, tmp_path: Path) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    try:
        dialog._load_external_subtitle(subtitle_path)
        dialog.subtitle_offset_spin.setValue(-0.25)

        assert dialog._subtitle_offset_ms == -250
        assert "Subtitle advance: 0.25 s" == dialog.status_label.text()

        dialog._refresh_external_subtitle(750)
        assert not dialog.subtitle_overlay.isHidden()
        dialog._refresh_external_subtitle(500)
        assert dialog.subtitle_overlay.isHidden()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_loading_a_different_external_subtitle_resets_sync_offset(
    qtbot,
    tmp_path: Path,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    first_path = tmp_path / "first.en.srt"
    second_path = tmp_path / "second.fr.srt"
    _write_subtitle(first_path)
    _write_subtitle(second_path)
    try:
        dialog._load_external_subtitle(first_path)
        dialog.subtitle_offset_spin.setValue(1.25)
        assert dialog._subtitle_offset_ms == 1250

        dialog._load_external_subtitle(second_path)

        assert dialog.subtitle_offset_spin.value() == pytest.approx(0.0)
        assert dialog._subtitle_offset_ms == 0
        assert not dialog.subtitle_sync_reset_button.isEnabled()
    finally:
        dialog.close()
        database.close()



@pytest.mark.ui
def test_sync_controls_disable_when_external_subtitles_are_turned_off(
    qtbot,
    tmp_path: Path,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    try:
        dialog.subtitle_combo.addItem(
            subtitle_path.name,
            ("external", str(subtitle_path.resolve())),
        )
        dialog.subtitle_combo.setCurrentIndex(1)
        assert dialog.subtitle_offset_spin.isEnabled()

        dialog.subtitle_offset_spin.setValue(0.5)
        assert dialog._subtitle_offset_ms == 500

        dialog.subtitle_combo.setCurrentIndex(0)

        assert not dialog.subtitle_offset_spin.isEnabled()
        assert not dialog.subtitle_sync_reset_button.isEnabled()
        assert dialog._subtitle_cues == ()
        assert dialog.subtitle_overlay.isHidden()
    finally:
        dialog.close()
        database.close()
