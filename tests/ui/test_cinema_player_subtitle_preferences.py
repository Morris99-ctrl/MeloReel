from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from meloreel.cinema.library import MovieListItem
from meloreel.database.connection import Database
from meloreel.ui.cinema.player_dialog import MoviePlayerDialog


def _create_dialog(
    qtbot,
    database: Database,
    movie: MovieListItem,
) -> MoviePlayerDialog:
    dialog = MoviePlayerDialog(database, movie)
    qtbot.addWidget(dialog)
    return dialog


def _make_database_and_movie(
    tmp_path: Path,
) -> tuple[Database, MovieListItem]:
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
    return database, movie


def _write_subtitle(path: Path) -> None:
    path.write_text(
        "1\n00:00:01,000 --> 00:00:02,000\nPersistent subtitle\n",
        encoding="utf-8",
    )


@pytest.mark.ui
def test_subtitle_appearance_is_restored_in_a_new_player_session(
    qtbot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database, movie = _make_database_and_movie(tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    colours = iter(
        (QColor("#112233"), QColor("#445566"), QColor("#778899"))
    )
    monkeypatch.setattr(
        "meloreel.ui.cinema.player_dialog.QColorDialog.getColor",
        lambda *_args: next(colours),
    )
    first_dialog = _create_dialog(qtbot, database, movie)
    restored_dialog: MoviePlayerDialog | None = None
    first_dialog_closed = False
    try:
        first_dialog._load_external_subtitle(subtitle_path)
        first_dialog.subtitle_font_size_spin.setValue(32)
        first_dialog.subtitle_background_opacity_slider.setValue(35)
        first_dialog.subtitle_position_combo.setCurrentIndex(
            first_dialog.subtitle_position_combo.findData("top")
        )
        first_dialog.subtitle_text_color_button.click()
        first_dialog.subtitle_background_color_button.click()
        first_dialog.subtitle_outline_width_spin.setValue(3)
        first_dialog.subtitle_outline_color_button.click()
        first_dialog.subtitle_shadow_strength_slider.setValue(88)

        first_dialog.close()
        first_dialog_closed = True
        restored_dialog = _create_dialog(qtbot, database, movie)

        assert restored_dialog.subtitle_font_size_spin.value() == 32
        assert restored_dialog.subtitle_background_opacity_slider.value() == 35
        assert restored_dialog.subtitle_position_combo.currentData() == "top"
        assert restored_dialog._subtitle_text_color == "#112233"
        assert restored_dialog._subtitle_background_color == "#445566"
        assert restored_dialog.subtitle_outline_width_spin.value() == 3
        assert restored_dialog._subtitle_outline_color == "#778899"
        assert restored_dialog.subtitle_shadow_strength_slider.value() == 88
        assert restored_dialog.subtitle_overlay.alignment() & Qt.AlignmentFlag.AlignTop

        restored_dialog._load_external_subtitle(subtitle_path)
        restored_dialog._refresh_external_subtitle(1000)
        markup = restored_dialog.subtitle_overlay.text()
        assert "font-size:32px" in markup
        assert "color:#112233" in markup
        assert "background-color:rgba(68,85,102,89)" in markup
        assert restored_dialog.subtitle_appearance_reset_button.isEnabled()

        restored_dialog.subtitle_appearance_reset_button.click()
        restored_dialog.close()
        restored_dialog = None
        restored_dialog = _create_dialog(qtbot, database, movie)
        assert restored_dialog.subtitle_font_size_spin.value() == 22
        assert restored_dialog.subtitle_background_opacity_slider.value() == 75
        assert restored_dialog.subtitle_position_combo.currentData() == "bottom"
        assert restored_dialog._subtitle_text_color == "#FFFFFF"
        assert restored_dialog._subtitle_background_color == "#000000"
        assert restored_dialog.subtitle_outline_width_spin.value() == 1
        assert restored_dialog._subtitle_outline_color == "#000000"
        assert restored_dialog.subtitle_shadow_strength_slider.value() == 55
    finally:
        if restored_dialog is not None:
            restored_dialog.close()
        if not first_dialog_closed:
            first_dialog.close()
        database.close()
