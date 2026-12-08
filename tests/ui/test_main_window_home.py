from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, ListeningSession, Movie, Track
from meloreel.ui.main_window import MainWindow


@pytest.mark.ui
def test_main_window_uses_live_home_dashboard(qtbot, tmp_path: Path) -> None:
    database_path = tmp_path / "meloreel.db"
    window = MainWindow(database_path)
    qtbot.addWidget(window)
    window.show()

    assert window.home_page is not None
    assert window.page_stack.currentWidget() is window.home_page
    assert window.home_page.metric_values["movies"].text() == "0"

    with window.database.session() as session:
        location = LibraryLocation(path="/test/movies", media_type="movie")
        session.add(location)
        session.flush()
        session.add(
            Movie(
                library_location_id=location.id,
                path="/test/movies/Example.mkv",
                file_size=100,
                modified_at_ns=100,
                title="Example Movie",
                added_at=datetime(2026, 12, 5, tzinfo=UTC),
            )
        )

    qtbot.mouseClick(window.navigation_buttons["Music"], Qt.MouseButton.LeftButton)
    qtbot.mouseClick(window.navigation_buttons["Home"], Qt.MouseButton.LeftButton)

    assert window.home_page.metric_values["movies"].text() == "1"
    assert window.home_page.recent_movies_table.rowCount() == 1
    assert window.home_page.recent_movies_table.item(0, 0).text() == "Example Movie"



@pytest.mark.ui
def test_main_window_home_play_again_uses_shared_music_queue(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    with window.database.session() as session:
        location = LibraryLocation(path="/test/music", media_type="music")
        session.add(location)
        session.flush()
        track = Track(
            library_location_id=location.id,
            path="/test/music/replay.mp3",
            file_size=100,
            modified_at_ns=100,
            title="Replay Track",
            is_available=True,
        )
        session.add(track)
        session.flush()
        track_id = track.id
        session.add(
            ListeningSession(
                track_id=track_id,
                track_title="Replay Track",
                artist_name="Example Artist",
                path_snapshot="/test/music/replay.mp3",
                started_at=datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
                listened_seconds=60,
                qualified_play=True,
            )
        )

    queued: list[list[int]] = []
    monkeypatch.setattr(
        window.playback_controller,
        "play_queue",
        lambda tracks: queued.append([track.id for track in tracks]),
    )
    window.home_page.refresh()
    window.home_page.recent_listening_table.selectRow(0)
    qtbot.mouseClick(
        window.home_page.play_recent_track_button,
        Qt.MouseButton.LeftButton,
    )

    assert queued == [[track_id]]
    assert window.page_stack.currentWidget() is window.music_page
    assert window.toast_notification.message_label.text() == "Playing Replay Track"

@pytest.mark.ui
def test_main_window_home_recent_additions_use_existing_music_and_cinema_flows(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    qtbot.addWidget(window)
    with window.database.session() as session:
        music_location = LibraryLocation(path="/test/music", media_type="music")
        movie_location = LibraryLocation(path="/test/movies", media_type="movie")
        session.add_all([music_location, movie_location])
        session.flush()
        track = Track(
            library_location_id=music_location.id,
            path="/test/music/new.mp3",
            file_size=100,
            modified_at_ns=100,
            title="New Track",
            is_available=True,
            added_at=datetime(2026, 12, 8, 10, 0, tzinfo=UTC),
        )
        movie = Movie(
            library_location_id=movie_location.id,
            path="/test/movies/new.mkv",
            file_size=500,
            modified_at_ns=100,
            title="New Movie",
            year=2026,
            is_available=True,
            added_at=datetime(2026, 12, 8, 11, 0, tzinfo=UTC),
        )
        session.add_all([track, movie])
        session.flush()
        track_id = track.id
        movie_id = movie.id

    queued: list[list[int]] = []
    monkeypatch.setattr(
        window.playback_controller,
        "play_queue",
        lambda tracks: queued.append([track.id for track in tracks]),
    )
    window.home_page.refresh()
    window.home_page.recent_tracks_table.selectRow(0)
    qtbot.mouseClick(
        window.home_page.play_added_track_button,
        Qt.MouseButton.LeftButton,
    )

    assert queued == [[track_id]]
    assert window.page_stack.currentWidget() is window.music_page

    window._show_page("Home")
    window.home_page.recent_movies_table.selectRow(0)
    qtbot.mouseClick(
        window.home_page.open_recent_movie_button,
        Qt.MouseButton.LeftButton,
    )

    assert window.page_stack.currentWidget() is window.cinema_page
    assert window.cinema_page._selected_movie_id() == movie_id
    assert window.cinema_page.search_input.text() == "New Movie"
