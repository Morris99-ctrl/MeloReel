"""Unified Velvet Vault 3D WebEngine application view and Python bridge."""

from __future__ import annotations

import calendar
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QWidget

from meloreel.analytics.service import ListeningAnalyticsService
from meloreel.cinema.analytics import CinemaViewingAnalyticsService
from meloreel.cinema.collections import MovieCollectionService
from meloreel.cinema.library import MovieLibraryService, MovieListItem
from meloreel.cinema.subtitle_preferences import (
    CinemaSubtitleAppearancePreferences,
    CinemaSubtitleAppearancePreferencesService,
)
from meloreel.core.preferences import AppPreferences, AppPreferencesService
from meloreel.dashboard.service import HomeDashboardService
from meloreel.database.backups import DatabaseBackupService
from meloreel.database.connection import Database
from meloreel.music.library import MusicLibraryService, TrackListItem
from meloreel.music.playback import PlaybackController

logger = logging.getLogger("meloreel.ui.vault_app")

VALID_WORKSPACES = frozenset({"Home", "Music", "Cinema", "Studio", "Analytics", "Settings"})


class VaultBridge(QObject):
    """Validated QWebChannel bridge between Velvet Vault 3D UI and Python services."""

    initial_state_requested = Signal()
    workspace_changed = Signal(str)
    sidebar_toggled = Signal(bool)
    play_track_requested = Signal(int)
    play_track_list_requested = Signal(list)
    toggle_play_pause_requested = Signal()
    next_track_requested = Signal()
    previous_track_requested = Signal()
    seek_requested = Signal(int)
    toggle_shuffle_requested = Signal()
    cycle_repeat_requested = Signal()
    export_m3u8_requested = Signal(list)
    classify_track_requested = Signal(int)
    add_music_folder_requested = Signal()
    scan_music_requested = Signal()
    audit_music_requested = Signal()
    add_movie_folder_requested = Signal()
    scan_movies_requested = Signal()
    audit_movies_requested = Signal()
    play_movie_requested = Signal(int)
    toggle_watchlist_requested = Signal(int)
    subtitle_prefs_saved = Signal(int, int, str, str)
    analytics_requested = Signal(int, int)
    verify_database_requested = Signal()
    create_backup_requested = Signal()
    restore_backup_requested = Signal(str)
    preferences_saved = Signal(str, int, bool, int)
    refresh_all_requested = Signal()
    studio_playback_started = Signal()
    studio_playback_stopped = Signal()

    @Slot()
    def requestInitialState(self) -> None:  # noqa: N802
        self.initial_state_requested.emit()

    @Slot(str)
    def onWorkspaceChanged(self, workspace: str) -> None:  # noqa: N802
        if workspace in VALID_WORKSPACES:
            self.workspace_changed.emit(workspace)

    @Slot(bool)
    def setSidebarCollapsed(self, collapsed: bool) -> None:  # noqa: N802
        self.sidebar_toggled.emit(bool(collapsed))

    @Slot(int)
    def playTrack(self, track_id: int) -> None:  # noqa: N802
        if not isinstance(track_id, bool) and int(track_id) > 0:
            self.play_track_requested.emit(int(track_id))

    @Slot("QVariantList")
    def playTrackList(self, track_ids: list[Any]) -> None:  # noqa: N802
        clean = [int(x) for x in track_ids if not isinstance(x, bool) and int(x) > 0]
        if clean:
            self.play_track_list_requested.emit(clean)

    @Slot()
    def togglePlayPause(self) -> None:  # noqa: N802
        self.toggle_play_pause_requested.emit()

    @Slot()
    def nextTrack(self) -> None:  # noqa: N802
        self.next_track_requested.emit()

    @Slot()
    def previousTrack(self) -> None:  # noqa: N802
        self.previous_track_requested.emit()

    @Slot(int)
    def seekPlayback(self, position_ms: int) -> None:  # noqa: N802
        self.seek_requested.emit(max(0, int(position_ms)))

    @Slot()
    def toggleShuffle(self) -> None:  # noqa: N802
        self.toggle_shuffle_requested.emit()

    @Slot()
    def cycleRepeatMode(self) -> None:  # noqa: N802
        self.cycle_repeat_requested.emit()

    @Slot("QVariantList")
    def exportM3U8(self, track_ids: list[Any]) -> None:  # noqa: N802
        clean = [int(x) for x in track_ids if not isinstance(x, bool) and int(x) > 0]
        self.export_m3u8_requested.emit(clean)

    @Slot(int)
    def classifyTrackGenre(self, track_id: int) -> None:  # noqa: N802
        if not isinstance(track_id, bool) and int(track_id) > 0:
            self.classify_track_requested.emit(int(track_id))

    @Slot()
    def addMusicFolder(self) -> None:  # noqa: N802
        self.add_music_folder_requested.emit()

    @Slot()
    def scanMusic(self) -> None:  # noqa: N802
        self.scan_music_requested.emit()

    @Slot()
    def auditMusic(self) -> None:  # noqa: N802
        self.audit_music_requested.emit()

    @Slot()
    def addMovieFolder(self) -> None:  # noqa: N802
        self.add_movie_folder_requested.emit()

    @Slot()
    def scanMovies(self) -> None:  # noqa: N802
        self.scan_movies_requested.emit()

    @Slot()
    def auditMovies(self) -> None:  # noqa: N802
        self.audit_movies_requested.emit()

    @Slot(int)
    def playMovie(self, movie_id: int) -> None:  # noqa: N802
        if not isinstance(movie_id, bool) and int(movie_id) > 0:
            self.play_movie_requested.emit(int(movie_id))

    @Slot(int)
    def toggleMovieWatchlist(self, movie_id: int) -> None:  # noqa: N802
        if not isinstance(movie_id, bool) and int(movie_id) > 0:
            self.toggle_watchlist_requested.emit(int(movie_id))

    @Slot(int, int, str, str)
    def saveSubtitlePrefs(  # noqa: N802
        self, size_px: int, opacity_pct: int, align: str, color: str
    ) -> None:
        self.subtitle_prefs_saved.emit(int(size_px), int(opacity_pct), str(align), str(color))

    @Slot(int, int)
    def loadAnalytics(self, year: int, month: int) -> None:  # noqa: N802
        self.analytics_requested.emit(int(year), int(month))

    @Slot()
    def verifyDatabase(self) -> None:  # noqa: N802
        self.verify_database_requested.emit()

    @Slot()
    def createBackup(self) -> None:  # noqa: N802
        self.create_backup_requested.emit()

    @Slot(str)
    def restoreBackup(self, path: str) -> None:  # noqa: N802
        self.restore_backup_requested.emit(str(path))

    @Slot(str, int, bool, int)
    def savePreferences(  # noqa: N802
        self, start_page: str, volume: int, auto_backups: bool, retention: int
    ) -> None:
        self.preferences_saved.emit(str(start_page), int(volume), bool(auto_backups), int(retention))

    @Slot()
    def refreshAll(self) -> None:  # noqa: N802
        self.refresh_all_requested.emit()

    @Slot()
    def studioPlaybackStarted(self) -> None:  # noqa: N802
        self.studio_playback_started.emit()

    @Slot()
    def studioPlaybackStopped(self) -> None:  # noqa: N802
        self.studio_playback_stopped.emit()


class VaultAppView(QWebEngineView):
    """Unified Velvet Vault 3D WebEngine surface hosting all MeloReel workspaces."""

    load_completed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("vaultAppView")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setStyleSheet("background: #0B0A10; border: none;")

        self.is_loaded = False
        self._pending_js_calls: list[tuple[str, tuple[Any, ...]]] = []
        self.html_path = Path(__file__).resolve().parent / "web" / "app.html"
        if not self.html_path.is_file():
            raise FileNotFoundError(f"Missing Velvet Vault app HTML: {self.html_path}")

        self.bridge = VaultBridge(self)
        self.web_channel = QWebChannel(self.page())
        self.web_channel.registerObject("meloreelVaultBridge", self.bridge)
        self.page().setWebChannel(self.web_channel)
        self.page().setBackgroundColor(QColor("#0B0A10"))

        settings = self.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)

        self.loadFinished.connect(self._on_load_finished)
        self.setUrl(QUrl.fromLocalFile(str(self.html_path)))

    def _on_load_finished(self, succeeded: bool) -> None:
        self.is_loaded = bool(succeeded)
        if not succeeded:
            logger.error("Velvet Vault 3D UI failed to load.")
            self._pending_js_calls.clear()
        else:
            pending_calls, self._pending_js_calls = self._pending_js_calls, []
            for method, args in pending_calls:
                self.call_js(method, *args)
        self.load_completed.emit(self.is_loaded)

    def call_js(self, method: str, *args: Any) -> None:
        """Invoke a method on window.meloreelApp with JSON-serialized arguments."""
        if not self.is_loaded:
            self._pending_js_calls.append((method, args))
            return
        encoded = ", ".join(json.dumps(a) for a in args)
        self.page().runJavaScript(f"window.meloreelApp && window.meloreelApp.{method}({encoded});")

    def shutdown(self) -> None:
        """Stop Studio Web Audio resources cleanly before exit."""
        self.call_js("shutdownStudio")


def serialize_home_data(service: HomeDashboardService) -> dict[str, Any]:
    """Serialize HomeDashboardService output for the Web UI."""
    data = service.load(limit=6)
    s = data.summary

    def _cw_item(m: Any) -> dict[str, Any]:
        pct = 0
        rem_label = ""
        if m.runtime_seconds and m.runtime_seconds > 0:
            pct = min(100, int(round((m.position_seconds / m.runtime_seconds) * 100)))
            rem_min = max(0, int((m.runtime_seconds - m.position_seconds) // 60))
            rem_label = f"{rem_min}m left"
        pos_min = int(m.position_seconds // 60)
        return {
            "id": m.movie_id,
            "title": m.title,
            "year": m.year,
            "progress_percent": pct,
            "progress_label": f"{pos_min}m watched",
            "remaining_label": rem_label,
        }

    return {
        "summary": {
            "tracks": s.tracks,
            "artists": s.artists,
            "albums": s.albums,
            "movies": s.movies,
            "playlists": s.playlists,
        },
        "continue_watching": [_cw_item(m) for m in data.continue_watching],
        "recent_tracks": [
            {
                "id": t.track_id,
                "title": t.title,
                "artist": t.artist,
                "album": t.album,
                "added_at": t.added_at.strftime("%b %d"),
            }
            for t in data.recently_added_tracks
        ],
        "recent_listening": [
            {
                "track_id": item.track_id,
                "title": item.title,
                "artist": item.artist,
                "played_at": item.started_at.strftime("%b %d %H:%M"),
            }
            for item in data.recent_listening
        ],
        "recent_movies": [
            {
                "id": m.movie_id,
                "title": m.title,
                "year": m.year,
                "added_at": m.added_at.strftime("%b %d"),
            }
            for m in data.recently_added_movies
        ],
    }


def serialize_tracks(tracks: list[TrackListItem]) -> list[dict[str, Any]]:
    """Serialize TrackListItem records for the Web UI."""
    items: list[dict[str, Any]] = []
    for t in tracks:
        sec = int(round(t.duration_seconds or 0))
        mins, rem = divmod(sec, 60)
        suffix = t.codec or Path(t.path).suffix.lstrip(".").upper() or "AUDIO"
        items.append({
            "id": t.id,
            "title": t.title,
            "artist": t.artist or "Unknown Artist",
            "album": t.album or "Single",
            "genre": t.genres or "Unknown",
            "codec": suffix,
            "duration": f"{mins}:{rem:02d}",
            "sec": sec,
            "plays": 0,
        })
    return items


def serialize_movies(movies: list[MovieListItem]) -> list[dict[str, Any]]:
    """Serialize MovieListItem records for the Web UI."""
    items: list[dict[str, Any]] = []
    for m in movies:
        dur_min = int((m.runtime_seconds or 0) // 60)
        h, rem_m = divmod(dur_min, 60)
        runtime = f"{h}h {rem_m}m" if h else (f"{rem_m}m" if rem_m else "—")
        pct = 0
        if m.runtime_seconds and m.last_position_seconds:
            pct = min(100, int(round((m.last_position_seconds / m.runtime_seconds) * 100)))
        items.append({
            "id": m.id,
            "title": m.title,
            "year": m.year,
            "genre": m.genres[0] if m.genres else "Film",
            "runtime": runtime,
            "rating": int(round(m.user_rating or 0)),
            "progress": pct,
            "watched": bool(m.is_watched),
            "watchlist": bool(m.is_watchlisted),
            "synopsis": m.overview or "",
        })
    return items


def serialize_analytics(
    listening_service: ListeningAnalyticsService,
    viewing_service: CinemaViewingAnalyticsService,
    year: int,
    month: int,
) -> dict[str, Any]:
    """Serialize monthly listening and cinema viewing reports for the Web UI."""
    lr = listening_service.monthly_report(year, month)
    vr = viewing_service.monthly_report(year, month)

    def fmt_mins(total_sec: float) -> str:
        hrs = total_sec / 3600.0
        if hrs >= 1.0:
            return f"{hrs:.1f} hrs"
        return f"{int(total_sec // 60)}m"

    music_by_day = {d.day.day: int(round(d.listened_seconds / 60)) for d in lr.daily}
    cinema_by_day = {d.day.day: int(round(d.watched_seconds / 60)) for d in vr.daily}
    days = [
        {"day": day_num, "musicMin": music_by_day.get(day_num, 0), "cinemaMin": cinema_by_day.get(day_num, 0)}
        for day_num in range(1, calendar.monthrange(year, month)[1] + 1)
    ]

    max_m = max((t.listened_seconds for t in lr.top_tracks), default=1.0) or 1.0
    max_mg = max((g.listened_seconds for g in lr.top_genres), default=1.0) or 1.0
    max_c = max((m.watched_seconds for m in vr.top_movies), default=1.0) or 1.0
    max_cg = max((g.watched_seconds for g in vr.top_genres), default=1.0) or 1.0

    return {
        "musicHours": fmt_mins(lr.listened_seconds),
        "qualifiedPlays": lr.qualified_plays,
        "topArtist": lr.top_artists[0].label if lr.top_artists else "—",
        "topTrack": lr.top_tracks[0].label if lr.top_tracks else "—",
        "cinemaHours": fmt_mins(vr.watched_seconds),
        "watchSessions": vr.sessions,
        "uniqueMovies": vr.unique_movies,
        "completedSessions": vr.completed_sessions,
        "days": days,
        "musicLeaders": [
            {
                "name": t.label,
                "sub": t.secondary or "",
                "val": f"{fmt_mins(t.listened_seconds)} · {t.plays} plays",
                "pct": int(round((t.listened_seconds / max_m) * 100)),
            }
            for t in lr.top_tracks[:5]
        ],
        "musicGenres": [
            {"genre": g.label, "val": fmt_mins(g.listened_seconds), "pct": int(round((g.listened_seconds / max_mg) * 100))}
            for g in lr.top_genres[:5]
        ],
        "cinemaLeaders": [
            {
                "name": m.title,
                "sub": f"{m.completions} completed",
                "val": f"{fmt_mins(m.watched_seconds)} · {m.sessions} sessions",
                "pct": int(round((m.watched_seconds / max_c) * 100)),
            }
            for m in vr.top_movies[:5]
        ],
        "cinemaGenres": [
            {"genre": g.label, "val": fmt_mins(g.watched_seconds), "pct": int(round((g.watched_seconds / max_cg) * 100))}
            for g in vr.top_genres[:5]
        ],
    }
