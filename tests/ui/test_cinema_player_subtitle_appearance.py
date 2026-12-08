from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtGui import QColor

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


@pytest.mark.ui
def test_external_subtitle_appearance_can_be_adjusted_and_reset(
    qtbot,
    tmp_path: Path,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    try:
        assert not dialog.subtitle_font_size_spin.isEnabled()
        assert not dialog.subtitle_background_opacity_slider.isEnabled()
        assert not dialog.subtitle_text_color_button.isEnabled()
        assert dialog.subtitle_text_color_button.text() == "Text: #FFFFFF"
        assert not dialog.subtitle_background_color_button.isEnabled()
        assert dialog.subtitle_background_color_button.text() == "Colour: #000000"
        assert dialog.subtitle_font_size_spin.value() == 22
        assert dialog.subtitle_background_opacity_slider.value() == 75

        dialog._load_external_subtitle(subtitle_path)

        assert dialog.subtitle_font_size_spin.isEnabled()
        assert dialog.subtitle_background_opacity_slider.isEnabled()
        assert dialog.subtitle_text_color_button.isEnabled()
        assert dialog.subtitle_background_color_button.isEnabled()
        assert not dialog.subtitle_appearance_reset_button.isEnabled()

        dialog.subtitle_font_size_spin.setValue(30)
        dialog.subtitle_background_opacity_slider.setValue(40)
        assert dialog.subtitle_background_opacity_label.text() == "40%"
        assert dialog.subtitle_appearance_reset_button.isEnabled()

        dialog._refresh_external_subtitle(1000)
        markup = dialog.subtitle_overlay.text()
        assert "font-size:30px" in markup
        assert "background-color:rgba(0,0,0,102)" in markup
        assert "Hello there!" in markup

        dialog.subtitle_appearance_reset_button.click()

        assert dialog.subtitle_font_size_spin.value() == 22
        assert dialog.subtitle_background_opacity_slider.value() == 75
        assert dialog.subtitle_background_opacity_label.text() == "75%"
        assert not dialog.subtitle_appearance_reset_button.isEnabled()

        dialog._refresh_external_subtitle(1000)
        markup = dialog.subtitle_overlay.text()
        assert "font-size:22px" in markup
        assert "background-color:rgba(0,0,0,191)" in markup
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_subtitle_appearance_is_retained_when_external_file_changes(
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
        dialog.subtitle_font_size_spin.setValue(28)
        dialog.subtitle_background_opacity_slider.setValue(55)

        dialog._load_external_subtitle(second_path)

        assert dialog.subtitle_font_size_spin.value() == 28
        assert dialog.subtitle_background_opacity_slider.value() == 55
        assert dialog.subtitle_background_opacity_label.text() == "55%"
        assert dialog.subtitle_appearance_reset_button.isEnabled()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_subtitle_appearance_controls_disable_when_external_subtitles_are_off(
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
        assert dialog.subtitle_font_size_spin.isEnabled()
        assert dialog.subtitle_background_opacity_slider.isEnabled()

        dialog.subtitle_combo.setCurrentIndex(0)

        assert not dialog.subtitle_font_size_spin.isEnabled()
        assert not dialog.subtitle_background_opacity_slider.isEnabled()
        assert not dialog.subtitle_text_color_button.isEnabled()
        assert not dialog.subtitle_background_color_button.isEnabled()
        assert not dialog.subtitle_appearance_reset_button.isEnabled()
        assert dialog._subtitle_cues == ()
        assert dialog.subtitle_overlay.isHidden()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_external_subtitle_text_colour_can_be_changed_and_reset(
    qtbot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    monkeypatch.setattr(
        "meloreel.ui.cinema.player_dialog.QColorDialog.getColor",
        lambda *_args: QColor("#FFD166"),
    )
    try:
        dialog._load_external_subtitle(subtitle_path)
        assert dialog._subtitle_text_color == "#FFFFFF"
        assert not dialog.subtitle_appearance_reset_button.isEnabled()

        dialog.subtitle_text_color_button.click()

        assert dialog._subtitle_text_color == "#FFD166"
        assert dialog.subtitle_text_color_button.text() == "Text: #FFD166"
        assert dialog.subtitle_appearance_reset_button.isEnabled()

        dialog._refresh_external_subtitle(1000)
        assert "color:#FFD166" in dialog.subtitle_overlay.text()

        dialog.subtitle_appearance_reset_button.click()

        assert dialog._subtitle_text_color == "#FFFFFF"
        assert dialog.subtitle_text_color_button.text() == "Text: #FFFFFF"
        assert not dialog.subtitle_appearance_reset_button.isEnabled()

        dialog._refresh_external_subtitle(1000)
        assert "color:#FFFFFF" in dialog.subtitle_overlay.text()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_external_subtitle_text_colour_is_retained_when_file_changes(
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
        lambda *_args: QColor("#80D8FF"),
    )
    try:
        dialog._load_external_subtitle(first_path)
        dialog.subtitle_text_color_button.click()

        dialog._load_external_subtitle(second_path)

        assert dialog._subtitle_text_color == "#80D8FF"
        assert dialog.subtitle_text_color_button.text() == "Text: #80D8FF"
        dialog._refresh_external_subtitle(1000)
        assert "color:#80D8FF" in dialog.subtitle_overlay.text()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_cancelling_subtitle_text_colour_picker_keeps_current_colour(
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
        dialog.subtitle_text_color_button.click()

        assert dialog._subtitle_text_color == "#FFFFFF"
        assert dialog.subtitle_text_color_button.text() == "Text: #FFFFFF"
        assert not dialog.subtitle_appearance_reset_button.isEnabled()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_external_subtitle_background_colour_can_be_changed_and_reset(
    qtbot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    subtitle_path = tmp_path / "sample.en.srt"
    _write_subtitle(subtitle_path)
    monkeypatch.setattr(
        "meloreel.ui.cinema.player_dialog.QColorDialog.getColor",
        lambda *_args: QColor("#336699"),
    )
    try:
        dialog._load_external_subtitle(subtitle_path)
        assert dialog._subtitle_background_color == "#000000"
        assert not dialog.subtitle_appearance_reset_button.isEnabled()

        dialog.subtitle_background_color_button.click()

        assert dialog._subtitle_background_color == "#336699"
        assert dialog.subtitle_background_color_button.text() == "Colour: #336699"
        assert dialog.subtitle_appearance_reset_button.isEnabled()

        dialog._refresh_external_subtitle(1000)
        assert "background-color:rgba(51,102,153,191)" in dialog.subtitle_overlay.text()

        dialog.subtitle_background_opacity_slider.setValue(40)
        dialog._refresh_external_subtitle(1000)
        assert "background-color:rgba(51,102,153,102)" in dialog.subtitle_overlay.text()

        dialog.subtitle_appearance_reset_button.click()

        assert dialog._subtitle_background_color == "#000000"
        assert dialog.subtitle_background_color_button.text() == "Colour: #000000"
        assert not dialog.subtitle_appearance_reset_button.isEnabled()

        dialog._refresh_external_subtitle(1000)
        assert "background-color:rgba(0,0,0,191)" in dialog.subtitle_overlay.text()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_external_subtitle_background_colour_is_retained_when_file_changes(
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
        lambda *_args: QColor("#884422"),
    )
    try:
        dialog._load_external_subtitle(first_path)
        dialog.subtitle_background_color_button.click()

        dialog._load_external_subtitle(second_path)

        assert dialog._subtitle_background_color == "#884422"
        assert dialog.subtitle_background_color_button.text() == "Colour: #884422"
        dialog._refresh_external_subtitle(1000)
        assert "background-color:rgba(136,68,34,191)" in dialog.subtitle_overlay.text()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_cancelling_subtitle_background_colour_picker_keeps_current_colour(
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
        dialog.subtitle_background_color_button.click()

        assert dialog._subtitle_background_color == "#000000"
        assert dialog.subtitle_background_color_button.text() == "Colour: #000000"
        assert not dialog.subtitle_appearance_reset_button.isEnabled()
    finally:
        dialog.close()
        database.close()
