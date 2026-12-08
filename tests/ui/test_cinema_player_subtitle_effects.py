from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QPixmap, QTextCursor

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
        f"1\n00:00:01,000 --> 00:00:02,000\n{text}\n",
        encoding="utf-8",
    )


def _outline_format(dialog: MoviePlayerDialog):
    cursor = QTextCursor(dialog.subtitle_overlay._text_document)
    cursor.select(QTextCursor.SelectionType.Document)
    return cursor.charFormat().textOutline()


@pytest.mark.ui
def test_external_subtitle_outline_and_shadow_can_be_adjusted_and_reset(
    qtbot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    monkeypatch.setattr(
        "meloreel.ui.cinema.player_dialog.QColorDialog.getColor",
        lambda *_args: QColor("#223344"),
    )
    try:
        assert not dialog.subtitle_outline_width_spin.isEnabled()
        assert not dialog.subtitle_outline_color_button.isEnabled()
        assert not dialog.subtitle_shadow_strength_slider.isEnabled()
        assert dialog.subtitle_outline_width_spin.value() == 1
        assert dialog.subtitle_shadow_strength_slider.value() == 55

        dialog._load_external_subtitle(subtitle_path)

        assert dialog.subtitle_outline_width_spin.isEnabled()
        assert dialog.subtitle_outline_color_button.isEnabled()
        assert dialog.subtitle_shadow_strength_slider.isEnabled()

        dialog.subtitle_outline_width_spin.setValue(3)
        dialog.subtitle_outline_color_button.click()
        dialog.subtitle_shadow_strength_slider.setValue(80)

        assert dialog._subtitle_outline_width_px == 3
        assert dialog._subtitle_outline_color == "#223344"
        assert dialog.subtitle_outline_color_button.text() == "Outline: #223344"
        assert dialog._subtitle_shadow_strength_percent == 80
        assert dialog.subtitle_shadow_strength_label.text() == "80%"
        assert dialog.subtitle_appearance_reset_button.isEnabled()

        dialog._refresh_external_subtitle(1000)

        outline = _outline_format(dialog)
        assert outline.widthF() == 3.0
        assert outline.color().name().upper() == "#223344"
        assert dialog.subtitle_overlay._shadow_document.toPlainText().strip() == (
            "Hello there!"
        )
        dialog.subtitle_overlay.resize(800, 240)
        rendered = QPixmap(dialog.subtitle_overlay.size())
        rendered.fill(QColor(0, 0, 0, 0))
        dialog.subtitle_overlay.render(rendered)
        assert not rendered.isNull()

        dialog.subtitle_appearance_reset_button.click()

        assert dialog.subtitle_outline_width_spin.value() == 1
        assert dialog._subtitle_outline_width_px == 1
        assert dialog._subtitle_outline_color == "#000000"
        assert dialog.subtitle_outline_color_button.text() == "Outline: #000000"
        assert dialog.subtitle_shadow_strength_slider.value() == 55
        assert dialog.subtitle_shadow_strength_label.text() == "55%"
        assert not dialog.subtitle_appearance_reset_button.isEnabled()
        assert _outline_format(dialog).widthF() == 1.0
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_subtitle_outline_and_shadow_are_retained_when_external_file_changes(
    qtbot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    first_path = tmp_path / "first.en.srt"
    second_path = tmp_path / "second.fr.srt"
    _write_subtitle(first_path, "First subtitle")
    _write_subtitle(second_path, "Deuxième sous-titre")
    monkeypatch.setattr(
        "meloreel.ui.cinema.player_dialog.QColorDialog.getColor",
        lambda *_args: QColor("#445566"),
    )
    try:
        dialog._load_external_subtitle(first_path)
        dialog.subtitle_outline_width_spin.setValue(2)
        dialog.subtitle_outline_color_button.click()
        dialog.subtitle_shadow_strength_slider.setValue(90)

        dialog._load_external_subtitle(second_path)

        assert dialog.subtitle_outline_width_spin.value() == 2
        assert dialog._subtitle_outline_color == "#445566"
        assert dialog.subtitle_outline_color_button.text() == "Outline: #445566"
        assert dialog.subtitle_shadow_strength_slider.value() == 90
        assert dialog.subtitle_appearance_reset_button.isEnabled()

        # The second cue starts at 1 second, so preview it before inspecting
        # the rendered shadow document. At the current 0 ms playhead the
        # overlay must correctly remain empty.
        assert dialog.subtitle_overlay._shadow_document.toPlainText().strip() == ""
        dialog._refresh_external_subtitle(1000)
        assert dialog.subtitle_overlay._shadow_document.toPlainText().strip() == (
            "Deuxième sous-titre"
        )
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_subtitle_effect_controls_disable_when_external_subtitles_are_off(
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
        assert dialog.subtitle_outline_width_spin.isEnabled()
        assert dialog.subtitle_outline_color_button.isEnabled()
        assert dialog.subtitle_shadow_strength_slider.isEnabled()

        dialog.subtitle_combo.setCurrentIndex(0)

        assert not dialog.subtitle_outline_width_spin.isEnabled()
        assert not dialog.subtitle_outline_color_button.isEnabled()
        assert not dialog.subtitle_shadow_strength_slider.isEnabled()
        assert not dialog.subtitle_appearance_reset_button.isEnabled()
        assert dialog.subtitle_overlay.isHidden()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_cancelling_subtitle_outline_colour_picker_keeps_current_colour(
    qtbot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    monkeypatch.setattr(
        "meloreel.ui.cinema.player_dialog.QColorDialog.getColor",
        lambda *_args: QColor(),
    )
    try:
        dialog._load_external_subtitle(subtitle_path)
        dialog.subtitle_outline_color_button.click()

        assert dialog._subtitle_outline_color == "#000000"
        assert dialog.subtitle_outline_color_button.text() == "Outline: #000000"
        assert not dialog.subtitle_appearance_reset_button.isEnabled()
    finally:
        dialog.close()
        database.close()
