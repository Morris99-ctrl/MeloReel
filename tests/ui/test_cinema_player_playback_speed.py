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


@pytest.mark.ui
def test_movie_player_dialog_offers_playback_speed_presets_and_updates_controller(
    qtbot,
    tmp_path: Path,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    try:
        assert [
            dialog.playback_rate_combo.itemData(index)
            for index in range(dialog.playback_rate_combo.count())
        ] == [0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0]
        assert dialog.playback_rate_combo.currentData() == 1.0

        dialog.playback_rate_combo.setCurrentIndex(
            dialog.playback_rate_combo.findData(1.5)
        )

        assert dialog.controller.playback_rate == pytest.approx(1.5)
        assert dialog.playback_rate_combo.currentData() == pytest.approx(1.5)
        assert dialog.status_label.text() == "Playback speed selected: 1.5×"
    finally:
        dialog.close()
        database.close()


@pytest.mark.ui
def test_movie_player_dialog_resets_speed_when_loading_another_title(
    qtbot,
    tmp_path: Path,
) -> None:
    database, dialog = _create_dialog(qtbot, tmp_path)
    try:
        dialog.controller.set_playback_rate(1.75)
        assert dialog.controller.playback_rate == pytest.approx(1.75)

        dialog.controller.load(dialog.movie, autoplay=False)

        assert dialog.controller.playback_rate == pytest.approx(1.0)
        assert dialog.playback_rate_combo.currentData() == pytest.approx(1.0)
    finally:
        dialog.close()
        database.close()
