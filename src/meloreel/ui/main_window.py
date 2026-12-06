"""Main MeloReel desktop window and initial navigation shell."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from meloreel.analytics.tracker import PlaybackAnalyticsTracker
from meloreel.core.preferences import AppPreferences, AppPreferencesService
from meloreel.database.connection import Database
from meloreel.ui.home.page import HomeDashboardPage
from meloreel.music.playback import PlaybackController
from meloreel.music.queue_state import PlaybackQueueState, PlaybackQueueStateService
from meloreel.ui.analytics.page import AnalyticsPage
from meloreel.ui.cinema.page import CinemaLibraryPage
from meloreel.ui.music.library_page import MusicLibraryPage
from meloreel.ui.music.player_bar import PlaybackBar
from meloreel.ui.settings.page import SettingsPage

logger = logging.getLogger("meloreel.ui.main_window")


class MainWindow(QMainWindow):
    """Main desktop shell with persisted application preferences."""

    NAVIGATION_ITEMS = (
        ("Home", "Overview"),
        ("Music", "Browse, play and organise your music."),
        ("Cinema", "Browse, play and manage your movie collection."),
        ("Analytics", "Explore your listening history and personal favourites."),
        ("Settings", "Configure startup and playback preferences."),
    )

    def __init__(
        self,
        database_path: Path,
        database: Database | None = None,
        artwork_directory: Path | None = None,
    ) -> None:
        super().__init__()
        self.database_path = database_path
        self.database = database or Database.from_path(database_path)
        self._owns_database = database is None
        self.database.initialize()
        self.preferences_service = AppPreferencesService(self.database)
        self.preferences = self.preferences_service.load()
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
        self.navigation_buttons: dict[str, QPushButton] = {}
        self._navigation_shortcuts: list[QShortcut] = []
        self._last_persisted_track_id: int | None = None
        self._closing = False
        self._restoring_playback_queue = False
        self._playback_checkpoint_timer = QTimer(self)
        self._playback_checkpoint_timer.setInterval(5_000)
        self._playback_checkpoint_timer.timeout.connect(self._checkpoint_playback_position)

        self.setWindowTitle("MeloReel")
        self.setMinimumSize(900, 600)
        self.resize(1240, 780)
        self._build_interface()
        self._apply_styles()
        self._install_navigation_shortcuts()
        self._connect_playback_queue_persistence()
        restored_tracks = self._restore_playback_queue()
        self._show_page(self.preferences.start_page)
        if restored_tracks:
            self.statusBar().showMessage(
                f"Previous queue restored with {restored_tracks:,} track(s). Press Play to resume the current track.",
                10_000,
            )
        else:
            self.statusBar().showMessage(f"Local database ready  •  {database_path}")

    def _build_interface(self) -> None:
        central_widget = QWidget(self)
        root_layout = QVBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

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

        root_layout.addWidget(content_row, 1)
        root_layout.addWidget(self.player_bar)
        self.setCentralWidget(central_widget)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(20, 28, 20, 20)
        layout.setSpacing(10)

        brand = QLabel("MeloReel")
        brand.setObjectName("brand")
        tagline = QLabel("YOUR ENTERTAINMENT UNIVERSE")
        tagline.setObjectName("tagline")
        layout.addWidget(brand)
        layout.addWidget(tagline)
        layout.addSpacing(28)

        section_label = QLabel("LIBRARY")
        section_label.setObjectName("sectionLabel")
        layout.addWidget(section_label)

        for shortcut_number, (name, _description) in enumerate(self.NAVIGATION_ITEMS, start=1):
            button = QPushButton(name)
            button.setObjectName("navigationButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(f"Open {name} (Ctrl+{shortcut_number})")
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda checked=False, page=name: self._show_page(page))
            self.navigation_buttons[name] = button
            layout.addWidget(button)

        layout.addStretch(1)
        footer = QLabel("OFFLINE-FIRST MEDIA LIBRARY")
        footer.setObjectName("sidebarFooter")
        footer.setWordWrap(True)
        layout.addWidget(footer)
        return sidebar

    def _install_navigation_shortcuts(self) -> None:
        """Install predictable section shortcuts and a direct Music search shortcut."""

        for shortcut_number, (page_name, _description) in enumerate(
            self.NAVIGATION_ITEMS, start=1
        ):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{shortcut_number}"), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(
                lambda page=page_name: self._show_page(page)
            )
            self._navigation_shortcuts.append(shortcut)

        search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        search_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        search_shortcut.setWhatsThis("Open Music and focus its search field")
        search_shortcut.activated.connect(self._focus_music_search)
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
        """Open Music and move keyboard focus directly to the search field."""

        self._show_page("Music")
        if self.music_page is not None:
            self.music_page.search_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self.music_page.search_edit.selectAll()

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
                self.page_stack.addWidget(self.music_page)
                continue

            if name == "Cinema":
                self.cinema_page = CinemaLibraryPage(self.database, self.artwork_directory, self)
                self.cinema_page.playback_started.connect(self.playback_controller.pause)
                self.playback_controller.playback_state_changed.connect(
                    self._on_music_playback_state_changed
                )
                self.page_stack.addWidget(self.cinema_page)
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
                )
                self.settings_page.preferences_saved.connect(self._on_preferences_saved)
                self.page_stack.addWidget(self.settings_page)
                continue

            if name == "Home":
                self.home_page = HomeDashboardPage(self.database, self)
                self.home_page.navigate_requested.connect(self._show_page)
                self.page_stack.addWidget(self.home_page)
                continue

    def _show_page(self, page_name: str) -> None:
        page_index = next(
            index for index, (name, _description) in enumerate(self.NAVIGATION_ITEMS)
            if name == page_name
        )
        self.page_stack.setCurrentIndex(page_index)
        if page_name == "Home" and self.home_page is not None:
            self.home_page.refresh()
        if page_name == "Analytics" and self.analytics_page is not None:
            self.analytics_page.refresh()
        for name, button in self.navigation_buttons.items():
            button.setChecked(name == page_name)

    def _on_preferences_saved(self, preferences: AppPreferences) -> None:
        self.preferences = preferences
        self.playback_controller.set_volume(preferences.default_volume_percent)

    def _on_music_playback_state_changed(self, state: str) -> None:
        if state == "playing" and self.cinema_page is not None:
            self.cinema_page.pause_active_movie()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt virtual method name
        self._closing = True
        self._playback_checkpoint_timer.stop()
        self._persist_playback_queue_state()
        if self.cinema_page is not None:
            self.cinema_page.shutdown()
        if self.music_page is not None:
            self.music_page.shutdown()
        self.listening_tracker.shutdown()
        self.playback_controller.shutdown()
        if self._owns_database:
            self.database.close()
        super().closeEvent(event)

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow, QWidget#contentPage { background: #101318; color: #F2F4F7; }
            QFrame#sidebar { background: #171B22; border-right: 1px solid #282E38; }
            QLabel#brand { color: #FFFFFF; font-size: 25px; font-weight: 700; }
            QLabel#tagline, QLabel#sectionLabel, QLabel#eyebrow, QLabel#cardEyebrow {
                color: #8D98A8; font-size: 9px; font-weight: 700; letter-spacing: 1.2px;
            }
            QPushButton#navigationButton {
                background: transparent; color: #AEB7C4; border: none;
                border-radius: 8px; padding: 11px 12px; text-align: left; font-size: 13px;
            }
            QPushButton#navigationButton:hover { background: #242B35; color: #FFFFFF; }
            QPushButton#navigationButton:checked {
                background: #293746; color: #FFFFFF; font-weight: 600;
                border-left: 3px solid #63D6B0; padding-left: 9px;
            }
            QLabel#sidebarFooter { color: #6E7887; font-size: 9px; letter-spacing: 0.8px; }
            QLabel#pageTitle { color: #FFFFFF; font-size: 32px; font-weight: 700; }
            QLabel#pageSubtitle { color: #A5AFBC; font-size: 14px; }
            QFrame#featureCard, QFrame#statusCard, QFrame#placeholderCard {
                background: #191F28; border: 1px solid #2A3340; border-radius: 12px;
            }
            QLabel#cardHeading { color: #F4F6F8; font-size: 17px; font-weight: 600; }
            QLabel#cardDescription, QLabel#placeholderText { color: #9AA5B3; font-size: 12px; }
            QLabel#statusValue { color: #63D6B0; font-size: 18px; font-weight: 600; }
            QStatusBar { background: #171B22; color: #8893A1; border-top: 1px solid #282E38; }
            """
        )
