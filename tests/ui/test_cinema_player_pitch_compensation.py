from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtMultimedia import QMediaPlayer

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


@pytest.mark.ui
def test_pitch_control_is_available_and_can_be_toggled(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    selected: list[bool] = []
    try:
        monkeypatch.setattr(
            dialog.controller,
            "pitch_compensation_availability",
            lambda: QMediaPlayer.PitchCompensationAvailability.Available,
        )
        monkeypatch.setattr(
            dialog.controller,
            "pitch_compensation_enabled",
            lambda: False,
        )
        monkeypatch.setattr(
            dialog.controller,
            "set_pitch_compensation",
            selected.append,
        )
        dialog._refresh_pitch_compensation_control()

        assert dialog.pitch_compensation_checkbox.isEnabled()
        assert not dialog.pitch_compensation_checkbox.isChecked()
        assert "CPU usage" in dialog.pitch_compensation_checkbox.toolTip()

        dialog.pitch_compensation_checkbox.setChecked(True)

        assert selected == [True]
        assert dialog.status_label.text() == "Pitch compensation enabled."
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_pitch_control_is_disabled_when_backend_does_not_support_it(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    try:
        monkeypatch.setattr(
            dialog.controller,
            "pitch_compensation_availability",
            lambda: QMediaPlayer.PitchCompensationAvailability.Unavailable,
        )
        monkeypatch.setattr(
            dialog.controller,
            "pitch_compensation_enabled",
            lambda: False,
        )
        dialog._refresh_pitch_compensation_control()

        assert not dialog.pitch_compensation_checkbox.isEnabled()
        assert not dialog.pitch_compensation_checkbox.isChecked()
        assert "not supported" in dialog.pitch_compensation_checkbox.toolTip()
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_pitch_control_is_checked_and_locked_when_backend_always_enables_it(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    try:
        monkeypatch.setattr(
            dialog.controller,
            "pitch_compensation_availability",
            lambda: QMediaPlayer.PitchCompensationAvailability.AlwaysOn,
        )
        monkeypatch.setattr(
            dialog.controller,
            "pitch_compensation_enabled",
            lambda: False,
        )
        dialog._refresh_pitch_compensation_control()

        assert dialog.pitch_compensation_checkbox.isChecked()
        assert not dialog.pitch_compensation_checkbox.isEnabled()
        assert "always enabled" in dialog.pitch_compensation_checkbox.toolTip()
    finally:
        dialog.close()
        database.close()
