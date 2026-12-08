from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, ListeningSession, Movie, Track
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
def test_home_recent_listening_can_play_only_available_tracks(qtbot, tmp_path: Path) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    with database.session() as session:
        location = LibraryLocation(path="/media/music", media_type="music")
        session.add(location)
        session.flush()
        available = Track(
            library_location_id=location.id,
            path="/media/music/available.mp3",
            file_size=100,
            modified_at_ns=100,
            title="Available Track",
            is_available=True,
        )
        unavailable = Track(
            library_location_id=location.id,
            path="/media/music/unavailable.mp3",
            file_size=100,
            modified_at_ns=200,
            title="Unavailable Track",
            is_available=False,
        )
        session.add_all([available, unavailable])
        session.flush()
        available_id = available.id
        session.add_all(
            [
                ListeningSession(
                    track_id=available_id,
                    track_title="Available Track",
                    artist_name="Example Artist",
                    path_snapshot="/media/music/available.mp3",
                    started_at=datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
                    listened_seconds=75,
                    qualified_play=True,
                ),
                ListeningSession(
                    track_id=unavailable.id,
                    track_title="Unavailable Track",
                    artist_name="Example Artist",
                    path_snapshot="/media/music/unavailable.mp3",
                    started_at=datetime(2026, 12, 7, 12, 0, tzinfo=UTC),
                    listened_seconds=90,
                    qualified_play=True,
                ),
            ]
        )

    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    requested: list[int] = []
    page.play_recent_track_requested.connect(requested.append)

    assert page.recent_listening_table.rowCount() == 2
    assert page.recent_listening_table.item(0, 0).text() == "Available Track"
    assert page.recent_listening_table.item(0, 0).data(Qt.ItemDataRole.UserRole) == available_id
    assert page.recent_listening_table.item(1, 0).data(Qt.ItemDataRole.UserRole) is None

    page.recent_listening_table.selectRow(0)
    assert page.play_recent_track_button.isEnabled()
    qtbot.mouseClick(page.play_recent_track_button, Qt.MouseButton.LeftButton)
    assert requested == [available_id]

    page.recent_listening_table.selectRow(1)
    assert not page.play_recent_track_button.isEnabled()
    qtbot.mouseClick(page.play_recent_track_button, Qt.MouseButton.LeftButton)
    assert requested == [available_id]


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

@pytest.mark.ui
def test_home_recent_additions_expose_music_and_cinema_actions(
    qtbot, tmp_path: Path
) -> None:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    with database.session() as session:
        music_location = LibraryLocation(path="/media/music", media_type="music")
        movie_location = LibraryLocation(path="/media/movies", media_type="movie")
        session.add_all([music_location, movie_location])
        session.flush()
        track = Track(
            library_location_id=music_location.id,
            path="/media/music/new.mp3",
            file_size=100,
            modified_at_ns=100,
            title="New Track",
            is_available=True,
        )
        movie = Movie(
            library_location_id=movie_location.id,
            path="/media/movies/new.mkv",
            file_size=500,
            modified_at_ns=100,
            title="New Movie",
            year=2026,
            is_available=True,
        )
        session.add_all([track, movie])
        session.flush()
        track_id = track.id
        movie_id = movie.id

    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    play_requests: list[int] = []
    open_requests: list[int] = []
    page.play_recent_track_requested.connect(play_requests.append)
    page.open_recent_movie_requested.connect(open_requests.append)

    assert page.recent_tracks_table.rowCount() == 1
    assert page.recent_movies_table.rowCount() == 1
    assert page.recent_tracks_table.item(0, 0).data(Qt.ItemDataRole.UserRole) == track_id
    assert page.recent_movies_table.item(0, 0).data(Qt.ItemDataRole.UserRole) == movie_id
    assert not page.play_added_track_button.isEnabled()
    assert not page.open_recent_movie_button.isEnabled()

    page.recent_tracks_table.selectRow(0)
    assert page.play_added_track_button.isEnabled()
    qtbot.mouseClick(page.play_added_track_button, Qt.MouseButton.LeftButton)
    assert play_requests == [track_id]

    page.recent_movies_table.selectRow(0)
    assert page.open_recent_movie_button.isEnabled()
    qtbot.mouseClick(page.open_recent_movie_button, Qt.MouseButton.LeftButton)
    assert open_requests == [movie_id]

    database.close()
