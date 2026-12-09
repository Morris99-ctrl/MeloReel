"""HTML Home dashboard backed by the existing read-only dashboard service."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QUrl, Signal, Slot, Qt
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QWidget

from meloreel.dashboard.service import HomeDashboardData, HomeDashboardService
from meloreel.database.connection import Database


logger = logging.getLogger("meloreel.ui.home.page")

_HOME_NAVIGATION_PAGES = frozenset({"Music", "Studio", "Cinema", "Analytics", "Settings"})


class HomeDashboardBridge(QObject):
    """Expose only Home dashboard navigation and catalogue actions to JavaScript."""

    navigate_requested = Signal(str)
    refresh_requested = Signal()
    resume_movie_requested = Signal(int)
    play_recent_track_requested = Signal(int)
    open_recent_movie_requested = Signal(int)

    @Slot(str)
    def navigate(self, page_name: str) -> None:
        """Navigate to an existing workspace, never to an arbitrary URL."""

        if page_name not in _HOME_NAVIGATION_PAGES:
            logger.warning("Ignored unsupported Home navigation request: %r", page_name)
            return
        self.navigate_requested.emit(page_name)

    @Slot()
    def refresh(self) -> None:
        self.refresh_requested.emit()

    @Slot(int)
    def resumeMovie(self, movie_id: int) -> None:  # noqa: N802 - Qt WebChannel API
        self._emit_catalogue_action(self.resume_movie_requested, movie_id)

    @Slot(int)
    def playRecentTrack(self, track_id: int) -> None:  # noqa: N802 - Qt WebChannel API
        self._emit_catalogue_action(self.play_recent_track_requested, track_id)

    @Slot(int)
    def openRecentMovie(self, movie_id: int) -> None:  # noqa: N802 - Qt WebChannel API
        self._emit_catalogue_action(self.open_recent_movie_requested, movie_id)

    @staticmethod
    def _emit_catalogue_action(signal: Any, item_id: int) -> None:
        if isinstance(item_id, bool) or int(item_id) <= 0:
            logger.warning("Ignored invalid Home catalogue action ID: %r", item_id)
            return
        signal.emit(int(item_id))


class HomeDashboardPage(QWebEngineView):
    """Home dashboard rendered locally with HTML, CSS and JavaScript."""

    navigate_requested = Signal(str)
    resume_movie_requested = Signal(int)
    play_recent_track_requested = Signal(int)
    open_recent_movie_requested = Signal(int)
    load_completed = Signal(bool)
    dashboard_updated = Signal(object)

    def __init__(self, database: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("homeDashboardPage")
        self.service = HomeDashboardService(database)
        self.dashboard_data: HomeDashboardData | None = None
        self._dashboard_payload: dict[str, Any] | None = None
        self.is_loaded = False
        self.html_path = Path(__file__).resolve().parent.parent / "web" / "home.html"

        self.bridge = HomeDashboardBridge(self)
        self.bridge.navigate_requested.connect(self.navigate_requested)
        self.bridge.refresh_requested.connect(self.refresh)
        self.bridge.resume_movie_requested.connect(self.resume_movie_requested)
        self.bridge.play_recent_track_requested.connect(
            self.play_recent_track_requested
        )
        self.bridge.open_recent_movie_requested.connect(
            self.open_recent_movie_requested
        )

        self.web_channel = QWebChannel(self.page())
        self.web_channel.registerObject("meloreelHomeBridge", self.bridge)
        self.page().setWebChannel(self.web_channel)
        self.page().setBackgroundColor(QColor("#0C0F14"))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet("background: #0C0F14; border: none;")

        settings = self.settings()
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
            False,
        )
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows,
            False,
        )

        self.loadFinished.connect(self._on_load_finished)
        if not self.html_path.is_file():
            raise FileNotFoundError(
                f"The bundled MeloReel Home dashboard is missing: {self.html_path}"
            )
        self.setUrl(QUrl.fromLocalFile(str(self.html_path)))
        self.refresh()

    def _on_load_finished(self, succeeded: bool) -> None:
        self.is_loaded = bool(succeeded)
        if not succeeded:
            logger.error("The local MeloReel HTML Home dashboard failed to load.")
        else:
            self._render_latest()
        self.load_completed.emit(bool(succeeded))

    def refresh(self) -> HomeDashboardData:
        """Load a fresh read-only snapshot and render it when HTML is available."""

        data = self.service.load()
        self.dashboard_data = data
        self._dashboard_payload = _dashboard_payload(data)
        if self.is_loaded:
            self._render_latest()
        self.dashboard_updated.emit(data)
        return data

    def _render_latest(self) -> None:
        if not self.is_loaded or self._dashboard_payload is None:
            return
        payload = json.dumps(
            self._dashboard_payload,
            ensure_ascii=True,
            separators=(",", ":"),
        )
        self.page().runJavaScript(
            "window.meloreelHome && "
            f"window.meloreelHome.renderDashboard({payload});"
        )

    def request_navigation(self, page_name: str) -> None:
        """Dispatch a navigation request through the validated WebChannel bridge."""

        self.bridge.navigate(page_name)


def _dashboard_payload(data: HomeDashboardData) -> dict[str, Any]:
    """Convert the typed service result into safe, presentation-ready primitives."""

    summary = data.summary
    continue_watching: list[dict[str, Any]] = []
    for movie in data.continue_watching:
        position = max(0.0, float(movie.position_seconds))
        runtime = (
            max(0.0, float(movie.runtime_seconds))
            if movie.runtime_seconds is not None
            else 0.0
        )
        if runtime > 0:
            progress_percent = int(min(position, runtime) / runtime * 100)
            progress_label = f"{progress_percent}% · {_format_runtime(position)}"
            remaining_label = _format_runtime(max(0.0, runtime - position))
        else:
            progress_percent = None
            progress_label = f"Resume at {_format_runtime(position)}"
            remaining_label = "Runtime unavailable"
        continue_watching.append(
            {
                "id": movie.movie_id,
                "title": movie.title,
                "year": movie.year,
                "progress_percent": progress_percent,
                "progress_label": progress_label,
                "remaining_label": remaining_label,
                "last_played": (
                    _format_datetime(movie.last_watched_at)
                    if movie.last_watched_at is not None
                    else "Previously played"
                ),
            }
        )

    recent_tracks = [
        {
            "id": track.track_id,
            "title": track.title,
            "artist": track.artist,
            "album": track.album,
            "added_at": _format_datetime(track.added_at),
            "can_play": track.track_id is not None,
        }
        for track in data.recently_added_tracks
    ]
    recent_movies = [
        {
            "id": movie.movie_id,
            "title": movie.title,
            "year": movie.year,
            "added_at": _format_datetime(movie.added_at),
            "can_open": movie.movie_id is not None,
        }
        for movie in data.recently_added_movies
    ]
    recent_listening = [
        {
            "id": item.track_id,
            "title": item.title,
            "artist": item.artist,
            "listened": _format_duration(item.listened_seconds),
            "started_at": _format_datetime(item.started_at),
            "qualified_play": item.qualified_play,
            "can_replay": item.track_id is not None,
        }
        for item in data.recent_listening
    ]

    return {
        "summary": {
            "tracks": summary.tracks,
            "artists": summary.artists,
            "albums": summary.albums,
            "movies": summary.movies,
            "playlists": summary.playlists,
            "music_folders": summary.music_folders,
            "movie_folders": summary.movie_folders,
            "total_folders": summary.music_folders + summary.movie_folders,
        },
        "continue_watching": continue_watching,
        "recent_tracks": recent_tracks,
        "recent_movies": recent_movies,
        "recent_listening": recent_listening,
    }


def _format_datetime(value: datetime) -> str:
    """Display stored UTC timestamps in the computer's local timezone."""

    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone().strftime("%d %b %Y")


def _format_runtime(seconds: float) -> str:
    """Format a saved movie playhead without assuming a known total runtime."""

    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    minutes, remainder = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {remainder:02d}s"
    return f"{remainder}s"
