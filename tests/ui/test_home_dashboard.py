import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, ListeningSession, Movie, Track
from meloreel.ui.home.page import HomeDashboardPage


def _wait_for_home(page: HomeDashboardPage, qtbot) -> None:
    qtbot.waitUntil(lambda: page.is_loaded, timeout=15000)
    result = {"ready": False}

    def check_ready() -> None:
        page.page().runJavaScript(
            'document.body.dataset.ready === "true" && '
            'document.documentElement.dataset.bridgeReady === "true"',
            lambda ready: result.update(ready=bool(ready)),
        )

    qtbot.waitUntil(
        lambda: (check_ready(), result["ready"])[1],
        timeout=15000,
    )


def _read_js(page: HomeDashboardPage, qtbot, expression: str):
    result = {"complete": False, "value": None}

    page.page().runJavaScript(
        f"JSON.stringify({expression})",
        lambda value: result.update(complete=True, value=value),
    )
    qtbot.waitUntil(lambda: result["complete"], timeout=5000)

    raw_value = result["value"]
    assert isinstance(raw_value, str), (
        "Qt WebEngine did not return a JSON string for the requested page value."
    )
    return json.loads(raw_value)


def _create_database(path: Path) -> Database:
    database = Database.from_path(path)
    database.initialize()
    return database


@pytest.mark.ui
def test_home_dashboard_renders_empty_library_and_all_empty_states(qtbot, tmp_path: Path) -> None:
    database = _create_database(tmp_path / "meloreel.db")
    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    _wait_for_home(page, qtbot)

    html_source = page.html_path.read_text(encoding="utf-8")
    assert "Content-Security-Policy" in html_source
    assert "qrc:///qtwebchannel/qwebchannel.js" in html_source
    assert "https://" not in html_source
    assert (page.html_path.parent / "home.css").is_file()
    assert (page.html_path.parent / "home.js").is_file()
    assert page.url().isLocalFile()

    assert page.objectName() == "homeDashboardPage"
    assert page.dashboard_data is not None
    assert page.dashboard_data.summary.tracks == 0
    assert page.dashboard_data.summary.movies == 0
    snapshot = _read_js(
        page,
        qtbot,
        """({
          tracks: document.querySelector('[data-metric="tracks"]').textContent,
          movies: document.querySelector('[data-metric="movies"]').textContent,
          tracksEmpty: !document.getElementById("tracksEmpty").hidden,
          moviesEmpty: !document.getElementById("moviesEmpty").hidden,
          listeningEmpty: !document.getElementById("listeningEmpty").hidden,
          continueEmpty: !document.getElementById("continueEmpty").hidden,
          ready: document.body.dataset.ready
        })""",
    )
    assert snapshot == {
        "tracks": "0",
        "movies": "0",
        "tracksEmpty": True,
        "moviesEmpty": True,
        "listeningEmpty": True,
        "continueEmpty": True,
        "ready": "true",
    }
    database.close()


@pytest.mark.ui
def test_home_recent_listening_replays_only_available_tracks(qtbot, tmp_path: Path) -> None:
    database = _create_database(tmp_path / "meloreel.db")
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
    _wait_for_home(page, qtbot)

    requested: list[int] = []
    page.play_recent_track_requested.connect(requested.append)
    snapshot = _read_js(
        page,
        qtbot,
        """({
          count: document.querySelectorAll("#recentListening .listening-row").length,
          titles: [...document.querySelectorAll("#recentListening .activity-title")].map(node => node.textContent),
          buttonsDisabled: [...document.querySelectorAll('#recentListening button[data-action="replay-track"]')].map(button => button.disabled)
        })""",
    )
    assert snapshot == {
        "count": 2,
        "titles": ["Available Track", "Unavailable Track"],
        "buttonsDisabled": [False, True],
    }

    page.page().runJavaScript(
        "document.querySelector(\"#recentListening button[data-action='replay-track']\").click()"
    )
    qtbot.waitUntil(lambda: requested == [available_id], timeout=5000)
    database.close()


@pytest.mark.ui
def test_home_quick_actions_navigate_to_existing_workspaces(qtbot, tmp_path: Path) -> None:
    database = _create_database(tmp_path / "meloreel.db")
    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    _wait_for_home(page, qtbot)

    requested: list[str] = []
    page.navigate_requested.connect(requested.append)
    for page_name in ("Music", "Cinema", "Analytics"):
        page.page().runJavaScript(
            f"document.querySelector('button[data-page=\"{page_name}\"]').click()"
        )
        qtbot.waitUntil(lambda: len(requested) >= (("Music", "Cinema", "Analytics").index(page_name) + 1), timeout=5000)

    assert requested == ["Music", "Cinema", "Analytics"]
    database.close()


@pytest.mark.ui
def test_home_continue_watching_displays_progress_and_resumes_movie(qtbot, tmp_path: Path) -> None:
    database = _create_database(tmp_path / "meloreel.db")
    with database.session() as session:
        location = LibraryLocation(path="/media/movies", media_type="movie")
        session.add(location)
        session.flush()
        known_runtime = Movie(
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
        unknown_runtime = Movie(
            library_location_id=location.id,
            path="/media/movies/unknown-runtime.mkv",
            file_size=400,
            modified_at_ns=124,
            title="The Mystery Film",
            runtime_seconds=None,
            last_position_seconds=420,
            last_watched_at=datetime(2026, 12, 7, 19, 0, tzinfo=UTC),
            is_available=True,
            is_watched=False,
        )
        session.add_all([known_runtime, unknown_runtime])
        session.flush()
        movie_id = known_runtime.id

    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    _wait_for_home(page, qtbot)

    requested: list[int] = []
    page.resume_movie_requested.connect(requested.append)
    snapshot = _read_js(
        page,
        qtbot,
        """({
          count: document.querySelectorAll("#continueGrid .continue-card").length,
          content: document.getElementById("continueGrid").textContent
        })""",
    )
    assert snapshot["count"] == 2
    assert "The Unfinished Film" in snapshot["content"]
    assert "25% · 30:00" in snapshot["content"]
    assert "1:30:00" in snapshot["content"]
    assert "The Mystery Film" in snapshot["content"]
    assert "Resume at 7:00" in snapshot["content"]
    assert "Runtime unavailable" in snapshot["content"]

    page.page().runJavaScript(
        "document.querySelector(\"#continueGrid button[data-action='resume']\").click()"
    )
    qtbot.waitUntil(lambda: requested == [movie_id], timeout=5000)
    database.close()


@pytest.mark.ui
def test_home_recent_additions_offer_music_and_cinema_actions(qtbot, tmp_path: Path) -> None:
    database = _create_database(tmp_path / "meloreel.db")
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
            added_at=datetime(2026, 12, 8, 10, 0, tzinfo=UTC),
        )
        movie = Movie(
            library_location_id=movie_location.id,
            path="/media/movies/new.mkv",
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

    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    _wait_for_home(page, qtbot)

    play_requests: list[int] = []
    open_requests: list[int] = []
    page.play_recent_track_requested.connect(play_requests.append)
    page.open_recent_movie_requested.connect(open_requests.append)
    snapshot = _read_js(
        page,
        qtbot,
        """({
          track: document.getElementById("recentTracks").textContent,
          movie: document.getElementById("recentMovies").textContent,
          trackEnabled: !document.querySelector('#recentTracks button[data-action="play-track"]').disabled,
          movieEnabled: !document.querySelector('#recentMovies button[data-action="open-movie"]').disabled
        })""",
    )
    assert "New Track" in snapshot["track"]
    assert "New Movie" in snapshot["movie"]
    assert snapshot["trackEnabled"] is True
    assert snapshot["movieEnabled"] is True

    page.page().runJavaScript(
        "document.querySelector(\"#recentTracks button[data-action='play-track']\").click()"
    )
    page.page().runJavaScript(
        "document.querySelector(\"#recentMovies button[data-action='open-movie']\").click()"
    )
    qtbot.waitUntil(
        lambda: play_requests == [track_id] and open_requests == [movie_id],
        timeout=5000,
    )
    database.close()

@pytest.mark.ui
def test_home_refresh_button_reloads_live_collection_data(qtbot, tmp_path: Path) -> None:
    database = _create_database(tmp_path / "meloreel.db")
    page = HomeDashboardPage(database)
    qtbot.addWidget(page)
    page.show()
    _wait_for_home(page, qtbot)

    assert page.dashboard_data is not None
    assert page.dashboard_data.summary.tracks == 0

    with database.session() as session:
        location = LibraryLocation(path="/media/music", media_type="music")
        session.add(location)
        session.flush()
        session.add(
            Track(
                library_location_id=location.id,
                path="/media/music/refresh.mp3",
                file_size=100,
                modified_at_ns=100,
                title="Refresh Test Track",
                is_available=True,
            )
        )

    page.page().runJavaScript('document.getElementById("refreshButton").click()')
    qtbot.waitUntil(
        lambda: (
            page.dashboard_data is not None
            and page.dashboard_data.summary.tracks == 1
        ),
        timeout=5000,
    )
    metric = _read_js(
        page,
        qtbot,
        'document.querySelector(\'[data-metric="tracks"]\').textContent',
    )
    assert metric == "1"
    database.close()
