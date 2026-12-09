from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt

from meloreel.ui.main_window import MainWindow
from meloreel.cinema.library import MovieListItem
from meloreel.music.library import TrackListItem
from meloreel.ui.vault_app import (
    VaultAppView,
    VaultBridge,
    serialize_movies,
    serialize_tracks,
)


def test_vault_bridge_validates_workspaces_and_ids() -> None:
    bridge = VaultBridge()
    workspaces: list[str] = []
    played_tracks: list[int] = []
    played_movies: list[int] = []
    bridge.workspace_changed.connect(workspaces.append)
    bridge.play_track_requested.connect(played_tracks.append)
    bridge.play_movie_requested.connect(played_movies.append)

    bridge.onWorkspaceChanged("Cinema")
    bridge.onWorkspaceChanged("https://example.com")
    bridge.playTrack(42)
    bridge.playTrack(-1)
    bridge.playMovie(7)
    bridge.playMovie(0)

    assert workspaces == ["Cinema"]
    assert played_tracks == [42]
    assert played_movies == [7]


def test_vault_serializers_use_library_record_fields() -> None:
    track = TrackListItem(
        id=1,
        title="Track",
        artist="Artist",
        album="Album",
        genres="Ambient",
        duration_seconds=125,
        path="C:/Music/track.mp3",
        artwork_path=None,
        mime_type="audio/mpeg",
        codec="mp3",
    )
    movie = MovieListItem(
        id=2,
        title="Movie",
        year=2025,
        runtime_seconds=5400,
        genres=("Drama",),
        path="C:/Movies/movie.mkv",
        poster_path=None,
        overview="A synopsis",
        last_position_seconds=2700,
        is_watched=False,
        is_watchlisted=True,
        user_rating=8.5,
        is_available=True,
    )

    assert serialize_tracks([track])[0] == {
        "id": 1,
        "title": "Track",
        "artist": "Artist",
        "album": "Album",
        "genre": "Ambient",
        "codec": "mp3",
        "duration": "2:05",
        "sec": 125,
        "plays": 0,
    }
    assert serialize_movies([movie])[0] == {
        "id": 2,
        "title": "Movie",
        "year": 2025,
        "genre": "Drama",
        "runtime": "1h 30m",
        "rating": 8,
        "progress": 50,
        "watched": False,
        "watchlist": True,
        "synopsis": "A synopsis",
    }


@pytest.mark.ui
def test_vault_app_view_loads_offline_velvet_vault_assets(qtbot) -> None:
    view = VaultAppView()
    qtbot.addWidget(view)

    assert view.html_path.is_file()
    html_source = view.html_path.read_text(encoding="utf-8")
    css_source = (view.html_path.parent / "vault.css").read_text(encoding="utf-8")
    js_source = (view.html_path.parent / "app.js").read_text(encoding="utf-8")

    assert "Content-Security-Policy" in html_source
    assert "qrc:///qtwebchannel/qwebchannel.js" in html_source
    assert "https://" not in html_source
    assert "https://" not in css_source
    assert "https://" not in js_source
    assert view.url().isLocalFile()

    qtbot.waitUntil(lambda: view.is_loaded, timeout=15000)

    bridge_state = {"ready": False}

    def check_bridge() -> None:
        view.page().runJavaScript(
            'document.documentElement.dataset.bridgeReady === "true"',
            lambda ready: bridge_state.update(ready=bool(ready)),
        )

    qtbot.waitUntil(lambda: (check_bridge(), bridge_state["ready"])[1], timeout=10000)


@pytest.mark.ui
def test_main_window_hosts_velvet_vault_and_cleans_up_on_close(
    qtbot, tmp_path: Path
) -> None:
    window = MainWindow(tmp_path / "meloreel.db")
    window.show()

    assert window.windowTitle() == "MeloReel"
    assert window.vault_view.objectName() == "vaultAppView"
    assert window.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

    qtbot.waitUntil(lambda: window.vault_view.is_loaded, timeout=15000)
    bridge_state = {"ready": False}

    def check_bridge() -> None:
        window.vault_view.page().runJavaScript(
            'document.documentElement.dataset.bridgeReady === "true"',
            lambda ready: bridge_state.update(ready=bool(ready)),
        )

    qtbot.waitUntil(lambda: (check_bridge(), bridge_state["ready"])[1], timeout=10000)

    window.vault_view.page().runJavaScript(
        'document.querySelector(".nav-item[data-tab=\\"cinema\\"]").click()'
    )
    qtbot.waitUntil(lambda: window._active_workspace == "Cinema", timeout=5000)

    window._show_page("Cinema")
    assert window._active_workspace == "Cinema"

    window._show_page("Studio")
    assert window._active_workspace == "Studio"

    destroyed: list[bool] = []
    window.vault_view.page().destroyed.connect(lambda *_args: destroyed.append(True))

    assert window.close()
    qtbot.waitUntil(lambda: len(destroyed) == 1, timeout=5000)
