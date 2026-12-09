"""Main MeloReel desktop window and initial navigation shell."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from meloreel.ui.theme import apply_workspace_theme
from meloreel.ui.command_palette import CommandPalette, PaletteEntry
from meloreel.ui.web_shell import HtmlNavigationPanel
from meloreel.ui.toast import ToastNotification
from meloreel.database.models import Movie
from meloreel.analytics.tracker import PlaybackAnalyticsTracker
from meloreel.core.preferences import AppPreferences, AppPreferencesService
from meloreel.database.connection import Database
from meloreel.database.backups import DatabaseBackupService
from meloreel.ui.home.page import HomeDashboardPage
from meloreel.music.playback import PlaybackController
from meloreel.music.queue_state import PlaybackQueueState, PlaybackQueueStateService
from meloreel.ui.analytics.page import AnalyticsPage
from meloreel.ui.cinema.page import CinemaLibraryPage
from meloreel.ui.music.library_page import MusicLibraryPage
from meloreel.ui.music.player_bar import PlaybackBar
from meloreel.ui.settings.page import SettingsPage
from meloreel.ui.studio.page import MusicStudioPage

logger = logging.getLogger("meloreel.ui.main_window")


class MainWindow(QMainWindow):
    """Main desktop shell with persisted application preferences."""

    NAVIGATION_ITEMS = (
        ("Home", "Overview"),
        ("Music", "Browse, play and organise your music."),
        ("Cinema", "Browse, play and manage your movie collection."),
        ("Analytics", "Explore your listening history and personal favourites."),
        ("Settings", "Configure preferences and database backups."),
        ("Studio", "Shape sounds with built-in synths and local audio DSP."),
    )

    def __init__(
        self,
        database_path: Path,
        database: Database | None = None,
        artwork_directory: Path | None = None,
    ) -> None:
        super().__init__()
        # Release the owned WebEngine views and pages as part of the accepted
        # close event, before Qt starts tearing down the shared WebEngine profile.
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
        self.playback_controller = PlaybackController(self)
        self.playback_controller.set_volume(self.preferences.default_volume_percent)
        self.listening_tracker = PlaybackAnalyticsTracker(
            self.database, self.playback_controller, self
        )
        self.player_bar = PlaybackBar(self.playback_controller, self)
        self.home_page: HomeDashboardPage | None = None
        self.music_page: MusicLibraryPage | None = None
        self.analytics_page: AnalyticsPage | None = None
        self.cinema_page: CinemaLibraryPage | None = None
        self.settings_page: SettingsPage | None = None
        self.studio_page: MusicStudioPage | None = None
        self.navigation_panel: HtmlNavigationPanel | None = None
        self.sidebar_collapsed = False
        self._navigation_shortcuts: list[QShortcut] = []
        self._last_persisted_track_id: int | None = None
        self._closing = False
        self._audio_owner = "Idle"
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
        self.setMinimumSize(900, 600)
        self.resize(1240, 780)
        self._build_interface()
        self._apply_styles()
        self.command_palette = CommandPalette(
            self.database, self._palette_commands(), self
        )
        self.command_palette.entry_selected.connect(self._handle_palette_entry)
        self._install_navigation_shortcuts()
        self._connect_playback_queue_persistence()
        restored_tracks = self._restore_playback_queue()
        self._show_page(self.preferences.start_page)
        if restored_tracks:
            self.show_toast(
                f"Restored {restored_tracks:,} queued track(s). Press Play to resume."
            )
        if self.backup_service is not None:
            QTimer.singleShot(1_500, self._run_scheduled_backup)

    def _run_scheduled_backup(self) -> None:
        """Create a daily automatic backup when enabled and due."""

        if self._closing or self.backup_service is None:
            return
        try:
            backup = self.backup_service.create_automatic_backup_if_due(
                enabled=self.preferences.automatic_backups_enabled,
                retention_count=self.preferences.backup_retention_count,
            )
        except Exception:
            logger.exception("Scheduled MeloReel database backup failed")
            return
        if backup is not None:
            logger.info("Created automatic MeloReel database backup: %s", backup.path)
            if self.settings_page is not None:
                self.settings_page.refresh_backups()

    def _build_interface(self) -> None:
        central_widget = QWidget(self)
        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        top_bar = self._build_top_bar()
        content_row = QWidget(central_widget)
        content_layout = QHBoxLayout(content_row)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        sidebar = self._build_sidebar()
        self.page_stack = QStackedWidget()
        self.page_stack.setObjectName("pageStack")
        self._build_pages()
        content_layout.addWidget(sidebar)
        content_layout.addWidget(self.page_stack, 1)

        root_layout.addWidget(top_bar, 0)
        root_layout.addWidget(content_row, 1)
        root_layout.addWidget(self.player_bar, 0)
        self.setCentralWidget(central_widget)
        self.toast_notification = ToastNotification(central_widget)


    def _build_top_bar(self) -> QFrame:
        """Build the persistent Velvet Vault header with real application actions."""

        bar = QFrame(self)
        bar.setObjectName("topBar")
        bar.setFixedHeight(68)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 9, 22, 9)
        layout.setSpacing(12)

        brand_mark = QLabel("◉")
        brand_mark.setObjectName("brandMark")
        brand_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_mark.setFixedSize(40, 40)

        brand_copy = QWidget(bar)
        brand_layout = QVBoxLayout(brand_copy)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(2)
        brand_name = QLabel("MeloReel")
        brand_name.setObjectName("topBarBrandName")
        brand_tagline = QLabel("VELVET VAULT  ·  YOUR ENTERTAINMENT UNIVERSE")
        brand_tagline.setObjectName("topBarTagline")
        brand_layout.addWidget(brand_name)
        brand_layout.addWidget(brand_tagline)
        layout.addWidget(brand_mark)
        layout.addWidget(brand_copy)
        layout.addStretch(1)

        self.command_center_button = QPushButton(
            "⌕   Search your vault, tracks, movies…   Ctrl+K"
        )
        self.command_center_button.setObjectName("commandCenterButton")
        self.command_center_button.setAccessibleName("Open Command Center")
        self.command_center_button.setToolTip("Search local media and application actions (Ctrl+K)")
        self.command_center_button.setMinimumWidth(300)
        self.command_center_button.setMaximumWidth(480)
        self.command_center_button.clicked.connect(self._open_command_palette)
        layout.addWidget(self.command_center_button, 1)

        focus_badge = QFrame(bar)
        focus_badge.setObjectName("audioFocusBadge")
        focus_layout = QHBoxLayout(focus_badge)
        focus_layout.setContentsMargins(11, 6, 13, 6)
        focus_layout.setSpacing(7)
        self.audio_focus_dot = QLabel("●")
        self.audio_focus_dot.setObjectName("audioFocusDot")
        self.audio_focus_dot.setProperty("owner", "idle")
        focus_caption = QLabel("AUDIO")
        focus_caption.setObjectName("audioFocusCaption")
        self.audio_focus_owner_label = QLabel("Idle")
        self.audio_focus_owner_label.setObjectName("audioFocusOwnerLabel")
        focus_layout.addWidget(self.audio_focus_dot)
        focus_layout.addWidget(focus_caption)
        focus_layout.addWidget(self.audio_focus_owner_label)
        layout.addWidget(focus_badge)

        self.top_bar = bar
        return bar

    def _set_audio_owner(self, owner: str) -> None:
        """Reflect the active playback engine in the persistent application header."""

        if owner not in {"Idle", "Music", "Cinema", "Studio"}:
            raise ValueError(f"Unsupported MeloReel audio owner: {owner!r}")
        self._audio_owner = owner
        if not hasattr(self, "audio_focus_owner_label"):
            return
        self.audio_focus_owner_label.setText(owner)
        self.audio_focus_dot.setProperty("owner", owner.casefold())
        self.audio_focus_dot.style().unpolish(self.audio_focus_dot)
        self.audio_focus_dot.style().polish(self.audio_focus_dot)
        self.audio_focus_dot.update()

    def _on_cinema_audio_state_changed(self, state: str) -> None:
        if state == "playing":
            self._set_audio_owner("Cinema")
        elif self._audio_owner == "Cinema":
            self._set_audio_owner("Idle")

    def _on_studio_playback_started(self) -> None:
        self._pause_music_for_studio()
        self._set_audio_owner("Studio")

    def _on_studio_playback_stopped(self) -> None:
        if self._audio_owner == "Studio":
            self._set_audio_owner("Idle")

    def _build_sidebar(self) -> HtmlNavigationPanel:
        """Create the locally hosted HTML navigation shell."""

        self.navigation_panel = HtmlNavigationPanel(self)
        self.sidebar = self.navigation_panel
        self.navigation_panel.navigation_requested.connect(self._show_page)
        self.navigation_panel.toggle_requested.connect(self.toggle_sidebar)
        self.navigation_panel.command_palette_requested.connect(
            self._open_command_palette
        )
        self.navigation_panel.set_active_page("Home")
        self.navigation_panel.set_collapsed(self.sidebar_collapsed)
        return self.navigation_panel

    def toggle_sidebar(self) -> None:
        """Switch between the expanded navigation panel and compact icon rail."""

        self.set_sidebar_collapsed(not self.sidebar_collapsed)

    def set_sidebar_collapsed(self, collapsed: bool) -> None:
        """Set the HTML navigation density without changing page navigation."""

        self.sidebar_collapsed = bool(collapsed)
        if self.navigation_panel is not None:
            self.navigation_panel.set_collapsed(self.sidebar_collapsed)

    def _install_navigation_shortcuts(self) -> None:
        """Install section, command palette and playback shortcuts."""
        for shortcut_number, (page_name, _description) in enumerate(
            self.NAVIGATION_ITEMS, start=1
        ):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{shortcut_number}"), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(lambda page=page_name: self._show_page(page))
            self._navigation_shortcuts.append(shortcut)

        search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        search_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        search_shortcut.setWhatsThis("Open the MeloReel command center")
        search_shortcut.activated.connect(self._open_command_palette)
        self._navigation_shortcuts.append(search_shortcut)

        playback_shortcuts = (
            ("Ctrl+Alt+Space", self.playback_controller.toggle_play_pause,
             "Toggle music playback"),
            ("Ctrl+Alt+Left", self.playback_controller.previous_track,
             "Play the previous track"),
            ("Ctrl+Alt+Right", self.playback_controller.next_track,
             "Play the next track"),
        )
        for sequence, callback, description in playback_shortcuts:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.setWhatsThis(description)
            shortcut.activated.connect(callback)
            self._navigation_shortcuts.append(shortcut)

    def _focus_music_search(self) -> None:
        """Open Music and focus its search field after any modal dialog closes."""
        self._show_page("Music")
        QTimer.singleShot(0, self._set_music_search_focus)

    def _set_music_search_focus(self) -> None:
        if self.music_page is None:
            return
        self.activateWindow()
        self.music_page.search_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.music_page.search_edit.selectAll()

    def _palette_commands(self) -> tuple[PaletteEntry, ...]:
        """Return the built-in offline commands displayed in the command center."""
        commands = []
        for action, page, description, keywords in (
            ("open_home", "Home", "Open the Home dashboard", "dashboard overview"),
            ("open_music", "Music", "Open the Music library", "tracks songs audio"),
            ("open_cinema", "Cinema", "Open the Cinema library", "movies films video"),
            ("open_analytics", "Analytics", "Open listening and viewing insights", "stats history"),
            ("open_settings", "Settings", "Open application preferences", "preferences configuration"),
            ("open_studio", "Studio", "Open the local audio studio", "audio synth equalizer dsp"),
        ):
            commands.append(
                PaletteEntry(
                    kind="command",
                    title=f"Open {page}",
                    subtitle=description,
                    action=action,
                    keywords=keywords,
                )
            )
        commands.extend(
            (
                PaletteEntry(
                    kind="command", title="Search Music",
                    subtitle="Open Music and focus its library search",
                    action="search_music", keywords="find track artist album song",
                ),
                PaletteEntry(
                    kind="command", title="Scan Music Library",
                    subtitle="Scan the currently selected music folder",
                    action="scan_music", keywords="refresh audio tracks",
                ),
                PaletteEntry(
                    kind="command", title="Add Music Folder",
                    subtitle="Register another local music folder",
                    action="add_music_folder", keywords="import directory location",
                ),
                PaletteEntry(
                    kind="command", title="Scan Movie Library",
                    subtitle="Scan the currently selected movie folder",
                    action="scan_movies", keywords="refresh cinema video",
                ),
                PaletteEntry(
                    kind="command", title="Add Movie Folder",
                    subtitle="Register another local movie folder",
                    action="add_movie_folder", keywords="import directory location",
                ),
                PaletteEntry(
                    kind="command", title="Resume Last Movie",
                    subtitle="Continue the most recently watched unfinished movie",
                    action="resume_movie", keywords="continue watching cinema",
                ),
                PaletteEntry(
                    kind="command", title="Resume Music Playback",
                    subtitle="Resume the current track at its saved playhead",
                    action="resume_music", keywords="continue audio play",
                ),
            )
        )
        return tuple(commands)

    def _open_command_palette(self) -> None:
        """Present the shared command palette without changing the current page."""
        self.command_palette.prepare_to_open()

    def _handle_palette_entry(self, entry: PaletteEntry) -> None:
        """Dispatch a selected command or local library result."""
        if entry.kind == "command":
            self._run_palette_action(entry.action)
            return

        if entry.kind == "track" and entry.entity_id is not None:
            tracks = self.music_page.service.list_tracks_by_ids([entry.entity_id])
            if not tracks:
                self.show_toast("That track is no longer available.")
                return
            self.playback_controller.play_queue(tracks)
            self._show_page("Music")
            self.show_toast(f"Playing {entry.title}")
            return

        if entry.kind in ("artist", "album"):
            self._show_page("Music")
            if entry.location_id is not None:
                location_index = self.music_page.location_combo.findData(entry.location_id)
                if location_index >= 0:
                    self.music_page.location_combo.setCurrentIndex(location_index)
            self.music_page._reset_browse_filters()
            self.music_page.search_edit.setText(entry.title)
            target_tab = (
                self.music_page._artists_tab_index
                if entry.kind == "artist"
                else self.music_page._albums_tab_index
            )
            self.music_page.browse_tabs.setCurrentIndex(target_tab)
            self.show_toast(f"Showing {entry.kind}: {entry.title}")
            return

        if entry.kind in ("playlist", "smart_playlist") and entry.entity_id is not None:
            self._show_page("Music")
            self.music_page._refresh_playlists()
            playlist_ref = (
                ("smart", entry.entity_id)
                if entry.kind == "smart_playlist"
                else entry.entity_id
            )
            index = self.music_page.playlist_combo.findData(playlist_ref)
            if index >= 0:
                self.music_page.playlist_combo.setCurrentIndex(index)
                self.music_page.browse_tabs.setCurrentIndex(
                    self.music_page._playlist_tab_index
                )
                self.show_toast(f"Opened playlist: {entry.title}")
            else:
                self.show_toast("That playlist is no longer available.")
            return

        if entry.kind == "collection" and entry.entity_id is not None:
            self._show_page("Cinema")
            self.cinema_page.search_input.clear()
            all_filter_index = self.cinema_page.filter_combo.findData("all")
            if all_filter_index >= 0:
                self.cinema_page.filter_combo.setCurrentIndex(all_filter_index)
            self.cinema_page.genre_combo.setCurrentIndex(0)
            self.cinema_page.year_combo.setCurrentIndex(0)
            index = self.cinema_page.collection_combo.findData(entry.entity_id)
            if index >= 0:
                self.cinema_page.collection_combo.setCurrentIndex(index)
                self.show_toast(f"Opened collection: {entry.title}")
            else:
                self.show_toast("That collection is no longer available.")
            return

        if entry.kind == "movie" and entry.entity_id is not None:
            self._open_movie_by_id(entry.entity_id, play=False)

    def _run_palette_action(self, action: str | None) -> None:
        if action in {
            "open_home", "open_music", "open_cinema", "open_analytics", "open_settings", "open_studio"
        }:
            page = {
                "open_home": "Home",
                "open_music": "Music",
                "open_cinema": "Cinema",
                "open_analytics": "Analytics",
                "open_settings": "Settings",
                "open_studio": "Studio",
            }[action]
            self._show_page(page)
            self.show_toast(f"Opened {page}")
        elif action == "search_music":
            self._focus_music_search()
        elif action == "add_music_folder":
            self._show_page("Music")
            self.music_page._choose_music_folder()
        elif action == "scan_music":
            self._show_page("Music")
            if self.music_page._active_worker is not None:
                self.show_toast("A music scan is already running.")
            elif self.music_page.location_combo.currentData() is None:
                self.show_toast("Add a Music folder before scanning.")
            else:
                self.music_page._scan_selected_location()
        elif action == "add_movie_folder":
            self._show_page("Cinema")
            self.cinema_page._choose_movie_folder()
        elif action == "scan_movies":
            self._show_page("Cinema")
            if self.cinema_page._active_worker is not None:
                self.show_toast("A movie scan is already running.")
            elif self.cinema_page.location_combo.currentData() is None:
                self.show_toast("Add a Movie folder before scanning.")
            else:
                self.cinema_page._scan_selected_location()
        elif action == "resume_movie":
            movies = self.cinema_page.service.list_movies(
                filter_mode="continue_watching",
                sort_by="recently_watched",
            )
            if movies:
                self._open_movie_by_id(movies[0].id, play=True)
            else:
                self.show_toast("There are no unfinished movies to resume.")
        elif action == "resume_music":
            if self.playback_controller.current_track is None:
                self.show_toast("There is no current music track.")
            else:
                self.playback_controller.play()
                self.show_toast("Resuming music playback.")

    def _resume_movie_from_home(self, movie_id: int) -> None:
        """Resume a selected Home movie through Cinema's existing playback flow."""

        self._open_movie_by_id(movie_id, play=True)

    def _play_recent_track_from_home(self, track_id: int) -> None:
        """Play an available Home track through the shared Music queue."""

        tracks = self.music_page.service.list_tracks_by_ids([int(track_id)])
        if not tracks:
            self.show_toast("That track is no longer available.")
            self.home_page.refresh()
            return

        track = tracks[0]
        self._show_page("Music")
        self.playback_controller.play_queue(tracks)
        self.show_toast(f"Playing {track.title}")

    def _open_recent_movie_from_home(self, movie_id: int) -> None:
        """Open a recently added movie in Cinema without starting playback."""

        self._open_movie_by_id(movie_id, play=False)

    def _open_movie_by_id(self, movie_id: int, *, play: bool) -> None:
        """Select or resume a movie, switching to its registered local folder."""
        with self.database.session() as session:
            movie = session.get(Movie, int(movie_id))
            if movie is None or not movie.is_available:
                self.show_toast("That movie is no longer available.")
                return
            location_id = movie.library_location_id
            title = movie.title

        self._show_page("Cinema")
        location_index = self.cinema_page.location_combo.findData(location_id)
        if location_index >= 0:
            self.cinema_page.location_combo.setCurrentIndex(location_index)
        self.cinema_page.collection_combo.setCurrentIndex(0)
        all_index = self.cinema_page.filter_combo.findData("all")
        if all_index >= 0:
            self.cinema_page.filter_combo.setCurrentIndex(all_index)
        self.cinema_page.genre_combo.setCurrentIndex(0)
        self.cinema_page.year_combo.setCurrentIndex(0)
        self.cinema_page.search_input.setText(title)
        self.cinema_page._select_movie_id(movie_id)
        if play:
            self.cinema_page._play_selected()
            self.show_toast(f"Resuming {title}")
        else:
            self.show_toast(f"Selected {title} in Cinema")

    def show_toast(self, message: str, timeout_ms: int = 3600) -> None:
        """Display a short-lived status message over the application shell."""
        self.toast_notification.show_message(message, timeout_ms)
        self._position_toast()

    def _position_toast(self) -> None:
        if not hasattr(self, "toast_notification") or not hasattr(self, "player_bar"):
            return
        host = self.centralWidget()
        if host is None or not self.toast_notification.isVisible():
            return
        self.toast_notification.adjustSize()
        margin = 22
        x = max(margin, host.width() - self.toast_notification.width() - margin)
        y = max(
            margin,
            host.height() - self.player_bar.height()
            - self.toast_notification.height() - 18,
        )
        self.toast_notification.move(x, y)
        self.toast_notification.raise_()

    def _connect_playback_queue_persistence(self) -> None:
        """Persist queue changes and playback mode changes in the existing settings table."""

        self.playback_controller.queue_changed.connect(
            self._persist_playback_queue_state
        )
        self.playback_controller.shuffle_changed.connect(
            self._persist_playback_queue_state
        )
        self.playback_controller.repeat_changed.connect(
            self._persist_playback_queue_state
        )
        self.playback_controller.playback_state_changed.connect(
            self._on_playback_checkpoint_state_changed
        )

    def _on_playback_checkpoint_state_changed(self, state: str) -> None:
        if self._closing or self._restoring_playback_queue:
            return
        if state == "playing":
            self._playback_checkpoint_timer.start()
        else:
            self._playback_checkpoint_timer.stop()
            self._persist_playback_queue_state()

    def _checkpoint_playback_position(self) -> None:
        if not self._closing and self._playback_checkpoint_timer.isActive():
            self._persist_playback_queue_state()

    def _persist_playback_queue_state(self, *_args) -> None:
        """Save stable track IDs and queue indexes, never media files or absolute paths."""

        if self._restoring_playback_queue:
            return
        queue = self.playback_controller.queue
        current_track = queue.current_track
        current_track_id = getattr(current_track, "id", None)
        if current_track_id != self._last_persisted_track_id:
            self._last_persisted_track_id = current_track_id
            self.playback_controller.set_resume_position_ms(0)
        state = PlaybackQueueState(
            track_ids=tuple(track.id for track in queue.tracks),
            order=queue.order_indices,
            current_position=queue.current_order_position,
            shuffle_enabled=queue.shuffle_enabled,
            shuffle_current_queue=queue.shuffle_current_queue,
            repeat_mode=queue.repeat_mode,
            position_ms=self.playback_controller.resume_position_ms,
        )
        try:
            self.playback_queue_state_service.save(state)
        except Exception:
            logger.exception("Could not persist playback queue state")

    def _restore_playback_queue(self) -> int:
        """Restore available tracks and queue position without starting audio playback."""

        state = self.playback_queue_state_service.load()
        if self.music_page is None:
            return 0
        try:
            loaded_tracks = self.music_page.service.list_tracks_by_ids(state.track_ids)
        except Exception:
            logger.exception("Could not load saved playback queue tracks")
            return 0

        tracks_by_id = {track.id: track for track in loaded_tracks}
        old_to_new: dict[int, int] = {}
        restored_tracks = []
        for old_index, track_id in enumerate(state.track_ids):
            track = tracks_by_id.get(track_id)
            if track is None:
                continue
            old_to_new[old_index] = len(restored_tracks)
            restored_tracks.append(track)

        restored_order = tuple(
            old_to_new[index] for index in state.order if index in old_to_new
        )
        resume_position_ms = 0
        if restored_tracks:
            saved_current_index = state.order[state.current_position]
            if saved_current_index in old_to_new:
                current_position = restored_order.index(old_to_new[saved_current_index])
                resume_position_ms = state.position_ms
            else:
                next_available = next(
                    (
                        old_to_new[index]
                        for index in state.order[state.current_position + 1:]
                        if index in old_to_new
                    ),
                    None,
                )
                if next_available is None:
                    next_available = next(iter(restored_order))
                current_position = restored_order.index(next_available)
        else:
            current_position = -1

        if restored_tracks:
            self._last_persisted_track_id = restored_tracks[restored_order[current_position]].id
        else:
            self._last_persisted_track_id = None

        self._restoring_playback_queue = True
        try:
            self.playback_controller.restore_queue(
                restored_tracks,
                restored_order,
                current_position,
                shuffle_enabled=state.shuffle_enabled,
                shuffle_current_queue=state.shuffle_current_queue,
                repeat_mode=state.repeat_mode,
                resume_position_ms=resume_position_ms,
            )
        except (TypeError, ValueError, IndexError):
            logger.exception("Saved playback queue could not be restored")
            return 0
        finally:
            self._restoring_playback_queue = False
        self._persist_playback_queue_state()
        if len(restored_tracks) != len(state.track_ids):
            logger.info(
                "Restored %s of %s saved queue entries because some tracks are unavailable.",
                len(restored_tracks),
                len(state.track_ids),
            )
        return len(restored_tracks)

    def _build_pages(self) -> None:
        for name, description in self.NAVIGATION_ITEMS:
            if name == "Music":
                self.music_page = MusicLibraryPage(
                    self.database, self.artwork_directory,
                    playback_controller=self.playback_controller,
                )
                self.music_page.status_message.connect(self.show_toast)
                self.page_stack.addWidget(self.music_page)
                continue

            if name == "Cinema":
                self.cinema_page = CinemaLibraryPage(self.database, self.artwork_directory, self)
                self.cinema_page.playback_started.connect(self._pause_music_for_cinema)
                self.cinema_page.playback_started.connect(self._pause_studio_for_cinema)
                self.cinema_page.audio_state_changed.connect(
                    self._on_cinema_audio_state_changed
                )
                self.cinema_page.status_message.connect(self.show_toast)
                self.playback_controller.playback_state_changed.connect(
                    self._on_music_playback_state_changed
                )
                self.page_stack.addWidget(self.cinema_page)
                continue

            if name == "Studio":
                self.studio_page = MusicStudioPage(self)
                self.studio_page.navigate_requested.connect(self._show_page)
                self.studio_page.playback_started.connect(self._on_studio_playback_started)
                self.studio_page.playback_stopped.connect(self._on_studio_playback_stopped)
                self.page_stack.addWidget(self.studio_page)
                continue

            if name == "Analytics":
                self.analytics_page = AnalyticsPage(
                    self.database,
                    playback_controller=self.playback_controller,
                )
                self.listening_tracker.report_changed.connect(self.analytics_page.refresh)
                self.page_stack.addWidget(self.analytics_page)
                continue

            if name == "Settings":
                self.settings_page = SettingsPage(
                    self.preferences_service,
                    self.database_path,
                    backup_service=self.backup_service,
                )
                self.settings_page.preferences_saved.connect(self._on_preferences_saved)
                self.settings_page.restore_backup_requested.connect(
                    self._restore_database_backup
                )
                self.page_stack.addWidget(self.settings_page)
                continue

            if name == "Home":
                self.home_page = HomeDashboardPage(self.database, self)
                self.home_page.navigate_requested.connect(self._show_page)
                self.home_page.resume_movie_requested.connect(
                    self._resume_movie_from_home
                )
                self.home_page.play_recent_track_requested.connect(
                    self._play_recent_track_from_home
                )
                self.home_page.open_recent_movie_requested.connect(
                    self._open_recent_movie_from_home
                )
                self.page_stack.addWidget(self.home_page)
                continue

    def _show_page(self, page_name: str) -> None:
        if page_name == "Studio":
            self._pause_music_for_studio()
        elif self.studio_page is not None:
            self.studio_page.pause()
        page_index = next(
            index for index, (name, _description) in enumerate(self.NAVIGATION_ITEMS)
            if name == page_name
        )
        self.page_stack.setCurrentIndex(page_index)
        active_workspace = {"Music": "music", "Studio": "studio", "Cinema": "cinema", "Analytics": "analytics", "Settings": "settings"}.get(page_name, "home")
        self.setProperty("activeWorkspace", active_workspace)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()
        if page_name == "Home" and self.home_page is not None:
            self.home_page.refresh()
        if page_name == "Analytics" and self.analytics_page is not None:
            self.analytics_page.refresh()
        if self.navigation_panel is not None:
            self.navigation_panel.set_active_page(page_name)

    def _on_preferences_saved(self, preferences: AppPreferences) -> None:
        self.preferences = preferences
        self.playback_controller.set_volume(preferences.default_volume_percent)

    def _restore_database_backup(self, backup_path: str) -> None:
        """Restore a selected snapshot only when database workers are idle."""

        if self.backup_service is None:
            return
        active_workers = []
        if self.music_page is not None and (
            self.music_page._active_worker is not None
            or self.music_page.thread_pool.activeThreadCount() > 0
        ):
            active_workers.append("Music")
        if self.cinema_page is not None and (
            self.cinema_page._active_worker is not None
            or self.cinema_page.thread_pool.activeThreadCount() > 0
        ):
            active_workers.append("Cinema")
        if self.cinema_page is not None and self.cinema_page._player_dialog is not None:
            active_workers.append("movie playback")
        if active_workers:
            QMessageBox.warning(
                self,
                "Cannot restore while work is active",
                "Stop the active " + ", ".join(active_workers)
                + " operation(s), then retry the restore.",
            )
            return

        answer = QMessageBox.question(
            self,
            "Restore database backup",
            "Restoring this backup replaces the current MeloReel database. "
            "A verified safety backup of the current database will be created first. "
            "MeloReel will close after the restore and must be reopened. "
            "Original media files are not affected. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self._automatic_backup_timer.stop()
        try:
            self._persist_playback_queue_state()
        except Exception:
            logger.exception("Could not persist playback queue before database restore")
        self.playback_controller.pause()
        self.listening_tracker.shutdown()
        self.playback_controller.shutdown()
        self._database_restore_attempted = True
        try:
            result = self.backup_service.restore_backup(Path(backup_path))
        except Exception as exc:
            logger.exception("MeloReel database restore failed")
            QMessageBox.critical(
                self,
                "Database restore failed",
                f"{exc}\n\nMeloReel will close. Keep the entire backups folder intact. "
                "It contains the safety snapshot needed to recover the previous database.",
            )
        else:
            QMessageBox.information(
                self,
                "Database restored",
                "The selected backup has been restored and verified. "
                f"Safety backup: {result.safety_backup.path}\n\n"
                "MeloReel will close now. Reopen the application to load the restored library.",
            )
        self.close()

    def _pause_music_for_cinema(self) -> None:
        """Pause Music only when its media engine is actually playing."""

        if (
            self.playback_controller.player.playbackState()
            == QMediaPlayer.PlaybackState.PlayingState
        ):
            self.playback_controller.pause()

    def _pause_studio_for_cinema(self) -> None:
        """Pause the independent Studio engine when Cinema takes audio focus."""

        if self.studio_page is not None:
            self.studio_page.pause()

    def _pause_music_for_studio(self) -> None:
        """Give Studio audio focus without losing the Music playhead."""

        if (
            self.playback_controller.player.playbackState()
            == QMediaPlayer.PlaybackState.PlayingState
        ):
            self.playback_controller.pause()
        if self.cinema_page is not None:
            self.cinema_page.pause_active_movie()

    def _on_music_playback_state_changed(self, state: str) -> None:
        if state != "playing":
            if self._audio_owner == "Music":
                self._set_audio_owner("Idle")
            return
        self._set_audio_owner("Music")
        if self.cinema_page is not None:
            self.cinema_page.pause_active_movie()
        if self.studio_page is not None:
            self.studio_page.pause()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt virtual method name
        super().resizeEvent(event)
        QTimer.singleShot(0, self._position_toast)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt virtual method name
        self._closing = True
        if hasattr(self, "command_palette"):
            self.command_palette.close()
        self._playback_checkpoint_timer.stop()
        self._automatic_backup_timer.stop()
        if not self._database_restore_attempted:
            self._persist_playback_queue_state()
        if self.studio_page is not None:
            self.studio_page.shutdown()
        if self.cinema_page is not None:
            if self._database_restore_attempted:
                self.cinema_page.thread_pool.waitForDone()
            else:
                self.cinema_page.shutdown()
        if self.music_page is not None:
            if self._database_restore_attempted:
                self.music_page._browse_state_save_timer.stop()
                self.music_page.thread_pool.waitForDone()
            else:
                self.music_page.shutdown()
        if not self._database_restore_attempted:
            self.listening_tracker.shutdown()
            self.playback_controller.shutdown()
        if self._owns_database:
            self.database.close()
        super().closeEvent(event)

    def _apply_styles(self) -> None:
        apply_workspace_theme(self, "shell")
