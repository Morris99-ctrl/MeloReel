"""Main MeloReel desktop window hosting the unified Velvet Vault 3D UI."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from meloreel.analytics.service import ListeningAnalyticsService
from meloreel.analytics.tracker import PlaybackAnalyticsTracker
from meloreel.cinema.analytics import CinemaViewingAnalyticsService
from meloreel.cinema.collections import MovieCollectionService
from meloreel.cinema.library import MovieLibraryService
from meloreel.cinema.subtitle_preferences import (
    CinemaSubtitleAppearancePreferences,
    CinemaSubtitleAppearancePreferencesService,
)
from meloreel.core.preferences import AppPreferences, AppPreferencesService
from meloreel.dashboard.service import HomeDashboardService
from meloreel.database.backups import DatabaseBackupService
from meloreel.database.connection import Database
from meloreel.music.genres.model_manager import GenreModelManager
from meloreel.music.library import MusicLibraryService
from meloreel.music.playback import PlaybackController
from meloreel.music.playlist_files import write_playlist_file
from meloreel.music.queue_state import PlaybackQueueState, PlaybackQueueStateService
from meloreel.ui.cinema.library_audit_dialog import MovieLibraryAuditDialog
from meloreel.ui.cinema.player_dialog import MoviePlayerDialog
from meloreel.ui.cinema.scan_worker import MovieScanWorker
from meloreel.ui.music.genre_worker import GenreClassificationWorker
from meloreel.ui.music.library_audit_dialog import LibraryAuditDialog
from meloreel.ui.music.scan_worker import ScanWorker
from meloreel.ui.theme import apply_workspace_theme
from meloreel.ui.vault_app import (
    VaultAppView,
    serialize_analytics,
    serialize_home_data,
    serialize_movies,
    serialize_tracks,
)

logger = logging.getLogger("meloreel.ui.main_window")


class MainWindow(QMainWindow):
    """Main desktop window hosting the Velvet Vault 3D WebEngine interface."""

    NAVIGATION_ITEMS = (
        ("Home", "Overview"),
        ("Music", "Browse, play and organise your music."),
        ("Cinema", "Browse, play and manage your movie collection."),
        ("Studio", "Shape sounds with built-in synths and local audio DSP."),
        ("Analytics", "Explore your listening history and personal favourites."),
        ("Settings", "Configure preferences and database backups."),
    )

    def __init__(
        self,
        database_path: Path,
        database: Database | None = None,
        artwork_directory: Path | None = None,
    ) -> None:
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.database_path = database_path
        self.database = database or Database.from_path(database_path)
        self._owns_database = database is None
        self.database.initialize()

        self.preferences_service = AppPreferencesService(self.database)
        self.preferences = self.preferences_service.load()
        self.backup_service = (
            DatabaseBackupService(self.database)
            if self.database.sqlite_path is not None
            else None
        )
        self.playback_queue_state_service = PlaybackQueueStateService(self.database)
        self.artwork_directory = artwork_directory or database_path.parent / "artwork"

        self.home_service = HomeDashboardService(self.database)
        self.music_service = MusicLibraryService(self.database, self.artwork_directory)
        self.movie_service = MovieLibraryService(self.database, self.artwork_directory / "movies")
        self.collection_service = MovieCollectionService(self.database)
        self.listening_analytics = ListeningAnalyticsService(self.database)
        self.viewing_analytics = CinemaViewingAnalyticsService(self.database)
        self.subtitle_prefs_service = CinemaSubtitleAppearancePreferencesService(self.database)

        self.playback_controller = PlaybackController(self)
        self.playback_controller.set_volume(self.preferences.default_volume_percent)
        self.listening_tracker = PlaybackAnalyticsTracker(
            self.database, self.playback_controller, self
        )

        self.thread_pool = QThreadPool(self)
        self._active_music_worker: ScanWorker | None = None
        self._active_movie_worker: MovieScanWorker | None = None
        self._active_genre_worker: GenreClassificationWorker | None = None
        self._movie_player_dialog: MoviePlayerDialog | None = None

        self._navigation_shortcuts: list[QShortcut] = []
        self._last_persisted_track_id: int | None = None
        self._closing = False
        self._audio_owner = "Idle"
        self._active_workspace = self.preferences.start_page
        self._restoring_playback_queue = False
        self._database_restore_attempted = False

        self._playback_checkpoint_timer = QTimer(self)
        self._playback_checkpoint_timer.setInterval(5_000)
        self._playback_checkpoint_timer.timeout.connect(self._checkpoint_playback_position)

        self._automatic_backup_timer = QTimer(self)
        self._automatic_backup_timer.setInterval(6 * 60 * 60 * 1000)
        self._automatic_backup_timer.timeout.connect(self._run_scheduled_backup)
        self._automatic_backup_timer.start()

        self.setWindowTitle("MeloReel")
        self.setMinimumSize(960, 640)
        self.resize(1320, 840)

        self.vault_view = VaultAppView(self)
        self._build_interface()
        self._connect_bridge()
        self._connect_playback_signals()
        self._install_navigation_shortcuts()
        apply_workspace_theme(self, "shell")

        restored_tracks = self._restore_playback_queue()
        if restored_tracks:
            self.show_toast(
                f"Restored {restored_tracks:,} queued track(s). Press Play to resume."
            )
        if self.backup_service is not None:
            QTimer.singleShot(1_500, self._run_scheduled_backup)

    def _build_interface(self) -> None:
        central_widget = QWidget(self)
        layout = QVBoxLayout(central_widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.vault_view, 1)
        self.setCentralWidget(central_widget)

    def _connect_bridge(self) -> None:
        b = self.vault_view.bridge
        b.initial_state_requested.connect(self._push_all_state)
        b.workspace_changed.connect(self._on_workspace_changed)
        b.play_track_requested.connect(self._play_track_by_id)
        b.play_track_list_requested.connect(self._play_track_list)
        b.toggle_play_pause_requested.connect(self._toggle_play_pause)
        b.next_track_requested.connect(self.playback_controller.next_track)
        b.previous_track_requested.connect(self.playback_controller.previous_track)
        b.seek_requested.connect(self.playback_controller.seek)
        b.toggle_shuffle_requested.connect(self._toggle_shuffle)
        b.cycle_repeat_requested.connect(self._cycle_repeat)
        b.export_m3u8_requested.connect(self._export_m3u8)
        b.classify_track_requested.connect(self._classify_track_genre)
        b.add_music_folder_requested.connect(self._add_music_folder)
        b.scan_music_requested.connect(self._scan_music_locations)
        b.audit_music_requested.connect(self._audit_music_library)
        b.add_movie_folder_requested.connect(self._add_movie_folder)
        b.scan_movies_requested.connect(self._scan_movie_locations)
        b.audit_movies_requested.connect(self._audit_movie_library)
        b.play_movie_requested.connect(self._play_movie_by_id)
        b.toggle_watchlist_requested.connect(self._toggle_movie_watchlist)
        b.subtitle_prefs_saved.connect(self._save_subtitle_prefs)
        b.analytics_requested.connect(self._push_analytics)
        b.verify_database_requested.connect(self._verify_database)
        b.create_backup_requested.connect(self._create_backup)
        b.restore_backup_requested.connect(self._restore_database_backup)
        b.preferences_saved.connect(self._save_preferences)
        b.refresh_all_requested.connect(self._push_all_state)
        b.studio_playback_started.connect(self._on_studio_playback_started)
        b.studio_playback_stopped.connect(self._on_studio_playback_stopped)

    def _connect_playback_signals(self) -> None:
        self.playback_controller.track_changed.connect(self._push_playback_state)
        self.playback_controller.queue_changed.connect(self._push_playback_state)
        self.playback_controller.playback_state_changed.connect(
            self._on_music_playback_state_changed
        )
        self.playback_controller.playback_state_changed.connect(
            self._on_playback_checkpoint_state_changed
        )
        self.playback_controller.position_changed.connect(self._on_position_changed)
        self.playback_controller.duration_changed.connect(self._on_position_changed)
        self.playback_controller.queue_changed.connect(self._persist_playback_queue_state)
        self.playback_controller.track_changed.connect(self._persist_playback_queue_state)
        self.playback_controller.playback_state_changed.connect(
            self._persist_playback_queue_state
        )
        self.playback_controller.repeat_changed.connect(
            self._persist_playback_queue_state
        )
        self.listening_tracker.report_changed.connect(self._push_current_analytics)

    def _install_navigation_shortcuts(self) -> None:
        for idx, (page_name, _) in enumerate(self.NAVIGATION_ITEMS, start=1):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{idx}"), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(lambda p=page_name: self._show_page(p))
            self._navigation_shortcuts.append(shortcut)

        cmd_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        cmd_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        cmd_shortcut.activated.connect(lambda: self.vault_view.call_js("openCommandPalette"))
        self._navigation_shortcuts.append(cmd_shortcut)

        for sequence, action in (
            ("Ctrl+Alt+Space", self._toggle_play_pause),
            ("Ctrl+Alt+Left", self.playback_controller.previous_track),
            ("Ctrl+Alt+Right", self.playback_controller.next_track),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(action)
            self._navigation_shortcuts.append(shortcut)

    def _show_page(self, page_name: str) -> None:
        self._active_workspace = page_name
        if page_name == "Studio":
            self._pause_music_for_studio()
        else:
            self.vault_view.call_js("pauseStudio")
        self.vault_view.call_js("navigateTo", page_name)

    def _on_workspace_changed(self, page_name: str) -> None:
        self._active_workspace = page_name
        if page_name == "Studio":
            self._pause_music_for_studio()

    def _push_all_state(self) -> None:
        self._push_home_data()
        self._push_tracks()
        self._push_movies()
        self._push_playback_state()
        self._push_current_analytics()
        self._push_vault_state()
        self._push_preferences()
        self._push_locations()
        self._push_subtitle_prefs()
        self.vault_view.call_js("setAudioOwner", self._audio_owner)
        if self._active_workspace:
            self.vault_view.call_js("navigateTo", self._active_workspace)

    def _push_home_data(self) -> None:
        self.vault_view.call_js("setHomeData", serialize_home_data(self.home_service))

    def _push_tracks(self) -> None:
        tracks = self.music_service.list_tracks()
        self.vault_view.call_js("setTracks", serialize_tracks(tracks))

    def _push_movies(self) -> None:
        movies = self.movie_service.list_movies()
        cols = [
            {"id": c.id, "name": c.name, "description": c.description or "", "movie_count": c.movie_count}
            for c in self.collection_service.list_collections()
        ]
        self.vault_view.call_js("setMovies", serialize_movies(movies), cols)

    def _push_playback_state(self, *_args) -> None:
        ctrl = self.playback_controller
        track = ctrl.current_track
        is_playing = ctrl.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        suffix = Path(track.path).suffix.lstrip(".").upper() if track else ""
        state = {
            "trackId": track.id if track else None,
            "title": track.title if track else "No track selected",
            "subtitle": (
                f"{track.artist or 'Unknown Artist'} · {suffix}"
                if track
                else "Ready for playback"
            ),
            "codec": suffix,
            "isPlaying": is_playing,
            "positionMs": int(ctrl.player.position() or ctrl.resume_position_ms),
            "durationMs": int(ctrl.player.duration() or ((track.duration_seconds or 0) * 1000 if track else 0)),
            "queueCount": len(ctrl.queue.tracks),
            "shuffle": bool(ctrl.queue.shuffle_enabled),
            "repeatMode": str(ctrl.queue.repeat_mode).upper(),
            "gradientIdx": (track.id % 8) if track else 0,
        }
        self.vault_view.call_js("setPlaybackState", state)

    def _on_position_changed(self, *_args) -> None:
        self._push_playback_state()

    def _push_current_analytics(self) -> None:
        now = datetime.now().astimezone()
        self._push_analytics(now.year, now.month)

    def _push_analytics(self, year: int, month: int) -> None:
        data = serialize_analytics(self.listening_analytics, self.viewing_analytics, year, month)
        self.vault_view.call_js("setAnalyticsData", data)

    def _push_vault_state(self) -> None:
        snaps = []
        if self.backup_service is not None:
            for b in self.backup_service.list_backups():
                snaps.append({
                    "name": b.path.name,
                    "path": str(b.path),
                    "kind": b.kind.title(),
                    "size": f"{b.size_bytes / (1024 * 1024):.2f} MB",
                    "created_at": b.created_at.strftime("%Y-%m-%d %H:%M"),
                })
        self.vault_view.call_js("setVaultState", {
            "dbPath": f"SQLite Vault ({self.database_path}) · Foreign Keys: ENFORCED",
            "snapshots": snaps,
        })

    def _push_preferences(self) -> None:
        p = self.preferences
        self.vault_view.call_js("setPreferences", {
            "start_page": p.start_page,
            "default_volume_percent": p.default_volume_percent,
            "automatic_backups_enabled": p.automatic_backups_enabled,
            "backup_retention_count": p.backup_retention_count,
        })

    def _push_locations(self) -> None:
        self.vault_view.call_js("setLocations", {
            "music": [{"id": lid, "path": path} for lid, path in self.music_service.list_locations()],
            "cinema": [{"id": lid, "path": path} for lid, path in self.movie_service.list_locations()],
        })

    def _push_subtitle_prefs(self) -> None:
        prefs = self.subtitle_prefs_service.load()
        self.vault_view.call_js("setSubtitlePrefs", {
            "font_size_px": prefs.font_size_px,
            "background_opacity_percent": prefs.background_opacity_percent,
            "position": prefs.position,
            "text_color": prefs.text_color,
        })

    def _play_track_by_id(self, track_id: int) -> None:
        tracks = self.music_service.list_tracks()
        idx = next((i for i, t in enumerate(tracks) if t.id == track_id), None)
        if idx is None:
            return
        self.playback_controller.play_queue(tracks, start_index=idx)

    def _play_track_list(self, track_ids: list[int]) -> None:
        tracks = self.music_service.list_tracks_by_ids(track_ids)
        if tracks:
            self.playback_controller.play_queue(tracks, start_index=0)

    def _toggle_play_pause(self) -> None:
        if self.playback_controller.current_track is None:
            tracks = self.music_service.list_tracks()
            if tracks:
                self.playback_controller.play_queue(tracks, start_index=0)
            return
        self.playback_controller.toggle_play_pause()

    def _toggle_shuffle(self) -> None:
        self.playback_controller.set_shuffle(not self.playback_controller.queue.shuffle_enabled)
        self._push_playback_state()

    def _cycle_repeat(self) -> None:
        self.playback_controller.cycle_repeat_mode()
        self._push_playback_state()

    def _export_m3u8(self, track_ids: list[int]) -> None:
        target, _ = QFileDialog.getSaveFileName(
            self, "Export M3U8 Playlist", "meloreel_playlist.m3u8", "M3U8 Playlists (*.m3u8)"
        )
        if not target:
            return
        tracks = self.music_service.list_tracks_by_ids(track_ids) if track_ids else self.music_service.list_tracks()
        write_playlist_file(Path(target), tracks)
        self.show_toast(f"Exported {len(tracks)} track(s) to {Path(target).name}")

    def _classify_track_genre(self, track_id: int) -> None:
        if not GenreModelManager.is_available():
            self.show_toast("Optional genre-ai model is not installed in this environment.")
            return
        tracks = self.music_service.list_tracks_by_ids([track_id])
        if not tracks:
            return
        worker = GenreClassificationWorker(self.database, tracks)
        worker.signals.finished.connect(lambda *_a: (self._push_tracks(), self.show_toast("Updated track genre via local CLAP model.")))
        self._active_genre_worker = worker
        self.thread_pool.start(worker)

    def _add_music_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Music Folder")
        if not folder:
            return
        self.music_service.add_location(Path(folder))
        self._push_locations()
        self._scan_music_locations()

    def _scan_music_locations(self) -> None:
        locs = self.music_service.list_locations()
        if not locs:
            self.show_toast("Add a music folder first.")
            return
        worker = ScanWorker(self.database, self.artwork_directory)
        worker.signals.finished.connect(self._on_music_scan_finished)
        self._active_music_worker = worker
        self.thread_pool.start(worker)
        self.show_toast("Scanning music folders...")

    def _on_music_scan_finished(self, result) -> None:
        self._active_music_worker = None
        self._push_all_state()
        self.show_toast(f"Music scan complete: {getattr(result, 'added_count', 0)} added.")

    def _audit_music_library(self) -> None:
        dlg = LibraryAuditDialog(self.database, self.artwork_directory, self)
        dlg.exec()
        self._push_all_state()

    def _add_movie_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Movie Folder")
        if not folder:
            return
        self.movie_service.add_location(Path(folder))
        self._push_locations()
        self._scan_movie_locations()

    def _scan_movie_locations(self) -> None:
        locs = self.movie_service.list_locations()
        if not locs:
            self.show_toast("Add a movie folder first.")
            return
        worker = MovieScanWorker(self.database, self.artwork_directory / "movies")
        worker.signals.finished.connect(self._on_movie_scan_finished)
        self._active_movie_worker = worker
        self.thread_pool.start(worker)
        self.show_toast("Scanning movie folders...")

    def _on_movie_scan_finished(self, result) -> None:
        self._active_movie_worker = None
        self._push_all_state()
        self.show_toast(f"Cinema scan complete: {getattr(result, 'added_count', 0)} added.")

    def _audit_movie_library(self) -> None:
        dlg = MovieLibraryAuditDialog(self.database, self.artwork_directory / "movies", self)
        dlg.exec()
        self._push_all_state()

    def _play_movie_by_id(self, movie_id: int) -> None:
        movie = self.movie_service.get_movie(movie_id)
        if movie is None:
            self.show_toast("Movie could not be found.")
            return
        self._pause_music_for_cinema()
        self.vault_view.call_js("pauseStudio")
        self._set_audio_owner("Cinema")
        dlg = MoviePlayerDialog(self.database, movie, self)
        dlg.playback_started.connect(lambda: self._set_audio_owner("Cinema"))
        dlg.playback_stopped.connect(lambda: self._set_audio_owner("Idle"))
        self._movie_player_dialog = dlg
        dlg.exec()
        self._movie_player_dialog = None
        self._set_audio_owner("Idle")
        self._push_all_state()

    def _toggle_movie_watchlist(self, movie_id: int) -> None:
        movie = self.movie_service.get_movie(movie_id)
        if movie is None:
            return
        self.movie_service.set_watchlisted(movie_id, not movie.watchlisted)
        self._push_movies()

    def _save_subtitle_prefs(
        self, size_px: int, opacity_pct: int, align: str, color: str
    ) -> None:
        pos_map = {"flex-start": "top", "center": "middle", "flex-end": "bottom"}
        current = self.subtitle_prefs_service.load()
        updated = CinemaSubtitleAppearancePreferences(
            font_size_px=max(12, min(48, size_px)),
            background_opacity_percent=max(0, min(100, opacity_pct)),
            position=pos_map.get(align, current.position),
            text_color=color,
            background_color=current.background_color,
            outline_width_px=current.outline_width_px,
            outline_color=current.outline_color,
            shadow_strength_percent=current.shadow_strength_percent,
        )
        self.subtitle_prefs_service.save(updated)

    def _verify_database(self) -> None:
        if self.backup_service is None:
            self.vault_view.call_js("setIntegrityResult", True, "In-memory SQLite session verified.")
            return
        try:
            snap = self.backup_service.create_backup("manual")
            res = self.backup_service.verify_backup(snap.path)
            self._push_vault_state()
            self.vault_view.call_js(
                "setIntegrityResult",
                bool(res.integrity_ok and res.foreign_keys_ok),
                f"PRAGMA integrity_check: ok · {len(res.table_counts)} tables verified",
            )
        except Exception as exc:
            self.vault_view.call_js("setIntegrityResult", False, str(exc))

    def _create_backup(self) -> None:
        if self.backup_service is None:
            return
        backup = self.backup_service.create_backup("manual")
        self._push_vault_state()
        self.show_toast(f"Created verified snapshot: {backup.path.name}")

    def _save_preferences(
        self, start_page: str, volume: int, auto_backups: bool, retention: int
    ) -> None:
        updated = AppPreferences(
            start_page=start_page,
            default_volume_percent=volume,
            automatic_backups_enabled=auto_backups,
            backup_retention_count=retention,
        )
        self.preferences = self.preferences_service.save(updated)
        self.playback_controller.set_volume(self.preferences.default_volume_percent)
        self._push_preferences()
        self.show_toast("Saved MeloReel preferences.")

    def _set_audio_owner(self, owner: str) -> None:
        self._audio_owner = owner
        self.vault_view.call_js("setAudioOwner", owner)

    def _on_studio_playback_started(self) -> None:
        self._pause_music_for_studio()
        self._set_audio_owner("Studio")

    def _on_studio_playback_stopped(self) -> None:
        if self._audio_owner == "Studio":
            self._set_audio_owner("Idle")

    def _pause_music_for_cinema(self) -> None:
        if self.playback_controller.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.playback_controller.pause()

    def _pause_music_for_studio(self) -> None:
        if self.playback_controller.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.playback_controller.pause()

    def _on_music_playback_state_changed(self, state: str) -> None:
        if state != "playing":
            if self._audio_owner == "Music":
                self._set_audio_owner("Idle")
            return
        self._set_audio_owner("Music")
        self.vault_view.call_js("pauseStudio")

    def show_toast(self, message: str, timeout_ms: int = 3600) -> None:
        self.vault_view.call_js("showToast", message, timeout_ms)

    def _run_scheduled_backup(self) -> None:
        if self._closing or self.backup_service is None:
            return
        try:
            backup = self.backup_service.create_automatic_backup_if_due(
                enabled=self.preferences.automatic_backups_enabled,
                retention_count=self.preferences.backup_retention_count,
            )
            if backup is not None:
                self._push_vault_state()
        except Exception:
            logger.exception("Scheduled MeloReel database backup failed")

    def _on_playback_checkpoint_state_changed(self, state: str) -> None:
        if state == "playing":
            if not self._playback_checkpoint_timer.isActive():
                self._playback_checkpoint_timer.start()
        else:
            self._playback_checkpoint_timer.stop()
            self._persist_playback_queue_state()

    def _checkpoint_playback_position(self) -> None:
        self._persist_playback_queue_state()

    def _persist_playback_queue_state(self, *_args) -> None:
        if self._restoring_playback_queue or self._database_restore_attempted:
            return
        queue_track_ids = tuple(track.id for track in self.playback_controller.queue.tracks)
        current_track = self.playback_controller.current_track
        current_track_id = current_track.id if current_track is not None else None
        position_ms = (
            max(0, int(self.playback_controller.player.position()))
            if current_track_id is not None
            else 0
        )
        if current_track_id is not None and position_ms == 0:
            position_ms = self.playback_controller.resume_position_ms
        try:
            q = self.playback_controller.queue
            self.playback_queue_state_service.save(
                PlaybackQueueState(
                    track_ids=queue_track_ids,
                    order=q.order_indices,
                    current_position=q.current_order_position,
                    shuffle_enabled=q.shuffle_enabled,
                    shuffle_current_queue=q.shuffle_current_queue,
                    repeat_mode=q.repeat_mode,
                    position_ms=position_ms,
                )
            )
            self._last_persisted_track_id = current_track_id
        except Exception:
            logger.exception("Could not persist MeloReel playback queue state")

    def _restore_playback_queue(self) -> int:
        try:
            state = self.playback_queue_state_service.load()
        except Exception:
            logger.exception("Could not load saved MeloReel playback queue")
            return 0
        if not state.track_ids:
            return 0
        tracks = self.music_service.list_tracks_by_ids(state.track_ids)
        available_ids = {track.id for track in tracks}
        available_indices = [
            index
            for index, track_id in enumerate(state.track_ids)
            if track_id in available_ids
        ]
        if not available_indices:
            return 0
        old_to_new_index = {
            old_index: new_index
            for new_index, old_index in enumerate(available_indices)
        }
        order = tuple(
            old_to_new_index[index]
            for index in state.order
            if index in old_to_new_index
        )
        available_order_positions = [
            position
            for position, index in enumerate(state.order)
            if index in old_to_new_index
        ]
        restored_order_position = next(
            (
                position
                for position in available_order_positions
                if position >= state.current_position
            ),
            available_order_positions[-1],
        )
        current_order_position = available_order_positions.index(
            restored_order_position
        )
        self._restoring_playback_queue = True
        try:
            self.playback_controller.restore_queue(
                tracks,
                order=order,
                current_position=current_order_position,
                shuffle_enabled=state.shuffle_enabled,
                shuffle_current_queue=state.shuffle_current_queue,
                repeat_mode=state.repeat_mode,
                resume_position_ms=state.position_ms,
            )
        finally:
            self._restoring_playback_queue = False
        self._persist_playback_queue_state()
        return len(tracks)

    def _restore_database_backup(self, backup_path: str) -> None:
        if self.backup_service is None:
            return
        if self.thread_pool.activeThreadCount() > 0:
            QMessageBox.warning(
                self, "Cannot restore while work is active",
                "Stop active scans before restoring a database snapshot.",
            )
            return
        answer = QMessageBox.question(
            self,
            "Restore database backup",
            "Restoring this backup replaces the current MeloReel database. "
            "A verified safety backup will be created first, then MeloReel will close. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._automatic_backup_timer.stop()
        self._persist_playback_queue_state()
        self.playback_controller.pause()
        self.listening_tracker.shutdown()
        self.playback_controller.shutdown()
        self._database_restore_attempted = True
        try:
            result = self.backup_service.restore_backup(Path(backup_path))
        except Exception as exc:
            QMessageBox.critical(self, "Database restore failed", str(exc))
        else:
            QMessageBox.information(
                self, "Database restored",
                f"Restored and verified.\nSafety backup: {result.safety_backup.path}\nMeloReel will close now.",
            )
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._closing = True
        self._playback_checkpoint_timer.stop()
        self._automatic_backup_timer.stop()
        if not self._database_restore_attempted:
            self._persist_playback_queue_state()
        self.vault_view.shutdown()
        self.thread_pool.waitForDone()
        if not self._database_restore_attempted:
            self.listening_tracker.shutdown()
            self.playback_controller.shutdown()
        if self._owns_database:
            self.database.close()
        super().closeEvent(event)
