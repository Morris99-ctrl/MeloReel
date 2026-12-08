from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt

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


def _write_subtitle(path: Path, text: str = "Hello there!") -> None:
    path.write_text(
        f"1\\n00:00:01,000 --> 00:00:02,000\\n{text}\\n",
        encoding="utf-8",
    )


def _alignment(position: str) -> Qt.AlignmentFlag:
    vertical = {
        "bottom": Qt.AlignmentFlag.AlignBottom,
        "middle": Qt.AlignmentFlag.AlignVCenter,
        "top": Qt.AlignmentFlag.AlignTop,
    }[position]
    return Qt.AlignmentFlag.AlignHCenter | vertical


@pytest.mark.ui
def test_external_subtitle_position_can_be_changed_and_reset(
    qtbot,
    tmp_path: Path,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    try:
        assert not dialog.subtitle_position_combo.isEnabled()
        assert dialog.subtitle_position_combo.currentData() == "bottom"

        dialog._load_external_subtitle(subtitle_path)

        assert dialog.subtitle_position_combo.isEnabled()
        assert dialog.subtitle_overlay.alignment() == _alignment("bottom")

        dialog.subtitle_position_combo.setCurrentIndex(
            dialog.subtitle_position_combo.findData("middle")
        )
        assert dialog.subtitle_overlay.alignment() == _alignment("middle")
        assert dialog.subtitle_appearance_reset_button.isEnabled()

        dialog.subtitle_position_combo.setCurrentIndex(
            dialog.subtitle_position_combo.findData("top")
        )
        assert dialog.subtitle_overlay.alignment() == _alignment("top")

        dialog.subtitle_appearance_reset_button.click()

        assert dialog.subtitle_position_combo.currentData() == "bottom"
        assert dialog.subtitle_overlay.alignment() == _alignment("bottom")
        assert not dialog.subtitle_appearance_reset_button.isEnabled()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_subtitle_position_is_retained_when_external_file_changes(
    qtbot,
    tmp_path: Path,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    first_path = tmp_path / "first.en.srt"
    second_path = tmp_path / "second.fr.srt"
    _write_subtitle(first_path, "First subtitle")
    _write_subtitle(second_path, "Deuxième sous-titre")
    try:
        dialog._load_external_subtitle(first_path)
        dialog.subtitle_position_combo.setCurrentIndex(
            dialog.subtitle_position_combo.findData("middle")
        )

        dialog._load_external_subtitle(second_path)

        assert dialog.subtitle_position_combo.currentData() == "middle"
        assert dialog.subtitle_overlay.alignment() == _alignment("middle")
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_subtitle_position_control_disables_when_external_subtitles_are_off(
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
        assert dialog.subtitle_position_combo.isEnabled()

        dialog.subtitle_combo.setCurrentIndex(0)

        assert not dialog.subtitle_position_combo.isEnabled()
        assert not dialog.subtitle_appearance_reset_button.isEnabled()
        assert dialog._subtitle_cues == ()
        assert dialog.subtitle_overlay.isHidden()
    finally:
        dialog.close()
        database.close()
