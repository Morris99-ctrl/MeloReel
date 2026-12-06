"""Main MeloReel desktop window and initial navigation shell."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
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
from meloreel.ui.analytics.page import AnalyticsPage
from meloreel.ui.cinema.page import CinemaLibraryPage
from meloreel.ui.music.library_page import MusicLibraryPage
from meloreel.ui.music.player_bar import PlaybackBar
from meloreel.ui.settings.page import SettingsPage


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

        self.setWindowTitle("MeloReel")
        self.setMinimumSize(900, 600)
        self.resize(1240, 780)
        self._build_interface()
        self._apply_styles()
        self._install_navigation_shortcuts()
        self._show_page(self.preferences.start_page)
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

    def _focus_music_search(self) -> None:
        """Open Music and move keyboard focus directly to the search field."""

        self._show_page("Music")
        if self.music_page is not None:
            self.music_page.search_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
            self.music_page.search_edit.selectAll()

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
