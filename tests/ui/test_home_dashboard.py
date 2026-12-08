from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Movie
from meloreel.ui.home.page import HomeDashboardPage


@pytest.mark.ui
def test_home_dashboard_shows_empty_states_for_new_library(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()

    assert page.objectName() == "homeDashboardPage"
    assert page.metric_values["tracks"].text() == "0"
    assert page.metric_values["movies"].text() == "0"
    assert not page.recent_tracks_table.isVisible()
    assert page.recent_tracks_empty.isVisible()
    assert page.recent_movies_empty.isVisible()
    assert page.recent_listening_empty.isVisible()
    assert page.continue_watching_empty.isVisible()
    assert not page.continue_watching_table.isVisible()
    assert not page.resume_movie_button.isEnabled()
    database.close()


@pytest.mark.ui
def test_home_dashboard_quick_actions_emit_navigation_requests(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    requested: list[str] = []
    page.navigate_requested.connect(requested.append)

    qtbot.mouseClick(page.open_music_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(page.open_cinema_button, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(page.open_analytics_button, Qt.MouseButton.LeftButton)

    assert requested == ["Music", "Cinema", "Analytics"]
    database.close()



@pytest.mark.ui
def test_home_continue_watching_displays_progress_and_resumes_selected_movie(
    qtbot, tmp_path: Path
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    with database.session() as session:
        location = LibraryLocation(path="/media/movies", media_type="movie")
        session.add(location)
        session.flush()
        movie = Movie(
            library_location_id=location.id,
            path="/media/movies/resume.mkv",
            file_size=500,
            modified_at_ns=123,
            title="The Unfinished Film",
            year=2024,
            runtime_seconds=7200,
            last_position_seconds=1800,
            last_watched_at=datetime(2026, 12, 7, 20, 0, tzinfo=UTC),
            is_available=True,
            is_watched=False,
        )
        session.add(movie)
        session.flush()
        movie_id = movie.id

    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    requested: list[int] = []
    page.resume_movie_requested.connect(requested.append)

    assert page.continue_watching_table.isVisible()
    assert page.continue_watching_table.rowCount() == 1
    assert page.continue_watching_table.item(0, 0).text() == "The Unfinished Film"
    assert page.continue_watching_table.item(0, 1).text() == "25% · 30:00"
    assert page.continue_watching_table.item(0, 2).text() == "1:30:00"
    assert not page.resume_movie_button.isEnabled()

    page.continue_watching_table.selectRow(0)
    assert page.resume_movie_button.isEnabled()
    qtbot.mouseClick(page.resume_movie_button, Qt.MouseButton.LeftButton)

    assert requested == [movie_id]
    database.close()
