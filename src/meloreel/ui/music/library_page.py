"""Music library screen for adding folders and browsing indexed tracks."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from meloreel.ui.theme import apply_workspace_theme
from meloreel.core.config import get_data_directory
from meloreel.core.browse_state import MusicBrowseState, MusicBrowseStateService
from meloreel.database.connection import Database
from meloreel.music.genres.model_manager import GenreModelManager, MODEL_SIZE_NOTE
from meloreel.music.library import MusicLibraryService, ScanProgress, ScanResult, TrackListItem
from meloreel.ui.music.library_audit_dialog import LibraryAuditDialog
from meloreel.ui.music.library_audit_worker import LibraryAuditWorker
from meloreel.music.playback import PlaybackController
from meloreel.music.playlists import PlaylistService
from meloreel.music.smart_playlists import SmartPlaylistService
from meloreel.music.playlist_files import read_playlist_file, write_playlist_file
from meloreel.music.playlist_backup import read_playlist_backup, write_playlist_backup
from meloreel.ui.music.genre_worker import GenreClassificationWorker, GenreModelInstallWorker
from meloreel.ui.music.scan_worker import ScanWorker
from meloreel.ui.music.smart_playlist_dialog import SmartPlaylistDialog

logger = logging.getLogger("meloreel.ui.music")


class MusicLibraryPage(QWidget):
    """A first usable music catalogue, with non-blocking folder scanning."""

    status_message = Signal(str)

    def __init__(
        self,
        database: Database,
        artwork_directory: Path,
        parent: QWidget | None = None,
        playback_controller: PlaybackController | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("musicLibraryPage")
        self.service = MusicLibraryService(database, artwork_directory)
        self.playlist_service = PlaylistService(database)
        self.smart_playlist_service = SmartPlaylistService(database)
        self.playback_controller = playback_controller or PlaybackController(self)
        self.browse_state_service = MusicBrowseStateService(database)
        self._saved_browse_state = self.browse_state_service.load()
        self._restoring_browse_state = True
        self._search_index_by_id: dict[int, str] = {}
        self._genre_keys_by_id: dict[int, frozenset[str]] = {}
        self._artwork_icon_cache: dict[str, QIcon] = {}
        self._browse_state_save_timer = QTimer(self)
        self._browse_state_save_timer.setSingleShot(True)
        self._browse_state_save_timer.setInterval(350)
        self._browse_state_save_timer.timeout.connect(self._save_browse_state)
        self._tracks_by_id: dict[int, TrackListItem] = {}
        self._all_tracks: list[TrackListItem] = []
        self._playlist_tracks: list[TrackListItem] = []
        self._playlist_summaries = []
        self._smart_playlist_summaries = []
        self._playlist_total_count = 0
        self._playlist_preview_truncated = False
        self._browse_filter: tuple[str, ...] | None = None
        self.thread_pool = QThreadPool(self)
        self._active_worker: ScanWorker | None = None
        self._active_audit_worker: LibraryAuditWorker | None = None
        self._active_model_worker: GenreModelInstallWorker | None = None
        self._active_genre_worker: GenreClassificationWorker | None = None
        self.genre_model_manager = GenreModelManager(
            get_data_directory() / "models" / "larger_clap_music"
        )
        self._build_interface()
        self._apply_styles()
        self._refresh_locations(preferred_id=self._saved_browse_state.location_id)
        self.search_edit.setText(self._saved_browse_state.search_text)
        self._refresh_playlists()
        self._refresh_tracks()
        saved_tab_indexes = {
            "tracks": self._tracks_tab_index,
            "albums": self._albums_tab_index,
            "artists": self._artists_tab_index,
            "playlist": self._playlist_tab_index,
        }
        self.browse_tabs.setCurrentIndex(
            saved_tab_indexes.get(self._saved_browse_state.active_tab, self._tracks_tab_index)
        )
        self._restoring_browse_state = False
        self._refresh_genre_ai_controls()

    def _build_interface(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(42, 38, 42, 30)
        layout.setSpacing(15)

        eyebrow = QLabel("MELOREEL  /  MUSIC")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Your music library")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Add a folder and MeloReel will catalogue the music inside it.")
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        summary_frame = QFrame()
        summary_frame.setObjectName("musicCollectionSummaryFrame")
        summary_layout = QHBoxLayout(summary_frame)
        summary_layout.setContentsMargins(14, 9, 14, 9)
        self.collection_summary_label = QLabel(
            "0 tracks  ·  0 artists  ·  0 albums  ·  0 genres"
        )
        self.collection_summary_label.setObjectName("musicCollectionSummaryLabel")
        summary_layout.addWidget(self.collection_summary_label)
        layout.addWidget(summary_frame)
        layout.addSpacing(2)

        library_toolbar = QHBoxLayout()
        library_toolbar.setSpacing(9)
        self.location_combo = QComboBox()
        self.location_combo.setObjectName("musicLocationCombo")
        self.location_combo.setMinimumWidth(260)
        self.location_combo.currentIndexChanged.connect(self._refresh_tracks)
        self.location_combo.currentIndexChanged.connect(self._schedule_browse_state_save)

        self.add_folder_button = QPushButton("+ Add Music Folder")
        self.add_folder_button.setObjectName("addMusicFolderButton")
        self.add_folder_button.clicked.connect(self._choose_music_folder)

        self.relocate_folder_button = QPushButton("Relocate Folder")
        self.relocate_folder_button.setObjectName("relocateMusicFolderButton")
        self.relocate_folder_button.setToolTip(
            "Update this library when its folder has moved. Keep the internal folder structure."
        )
        self.relocate_folder_button.clicked.connect(self._relocate_selected_location)

        self.scan_button = QPushButton("Scan Selected")
        self.scan_button.setObjectName("scanMusicButton")
        self.scan_button.clicked.connect(self._scan_selected_location)

        self.audit_button = QPushButton("Audit Library")
        self.audit_button.setObjectName("auditMusicLibraryButton")
        self.audit_button.setToolTip(
            "Find exact duplicate files, incomplete metadata, missing artwork and unavailable entries. This is read only."
        )
        self.audit_button.clicked.connect(self._audit_library)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self._refresh_library_views)

        self.library_tools_button = QToolButton(self)
        self.library_tools_button.setObjectName("musicLibraryToolsButton")
        self.library_tools_button.setText("Library Tools")
        self.library_tools_button.setToolTip(
            "Relocate a registered folder, audit the library or refresh its catalogue."
        )
        self.library_tools_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.library_tools_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.library_tools_menu = QMenu(self.library_tools_button)
        self.relocate_folder_action = self.library_tools_menu.addAction("Relocate Folder")
        self.audit_library_action = self.library_tools_menu.addAction("Audit Library")
        self.refresh_library_action = self.library_tools_menu.addAction("Refresh Library")
        self.relocate_folder_action.triggered.connect(
            lambda _checked=False: self.relocate_folder_button.click()
        )
        self.audit_library_action.triggered.connect(lambda _checked=False: self.audit_button.click())
        self.refresh_library_action.triggered.connect(lambda _checked=False: self.refresh_button.click())
        self.library_tools_button.setMenu(self.library_tools_menu)
        self.library_tools_menu.aboutToShow.connect(self._sync_library_tools_menu)

        self.install_genre_model_button = QPushButton("Set Up Genre AI")
        self.install_genre_model_button.setObjectName("installGenreModelButton")
        self.install_genre_model_button.clicked.connect(self._install_genre_model)
        self.classify_genres_button = QPushButton("Classify Missing Genres")
        self.classify_genres_button.setObjectName("classifyMissingGenresButton")
        self.classify_genres_button.clicked.connect(self._classify_missing_genres)
        self.classify_genres_button.setEnabled(False)

        self.genre_ai_button = QToolButton(self)
        self.genre_ai_button.setObjectName("genreAiToolsButton")
        self.genre_ai_button.setText("Genre AI")
        self.genre_ai_button.setToolTip(
            "Set up the optional local model or classify tracks without embedded genre tags."
        )
        self.genre_ai_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.genre_ai_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.genre_ai_menu = QMenu(self.genre_ai_button)
        self.install_genre_model_action = self.genre_ai_menu.addAction("Set Up Genre AI")
        self.classify_missing_genres_action = self.genre_ai_menu.addAction(
            "Classify Missing Genres"
        )
        self.install_genre_model_action.triggered.connect(
            lambda _checked=False: self.install_genre_model_button.click()
        )
        self.classify_missing_genres_action.triggered.connect(
            lambda _checked=False: self.classify_genres_button.click()
        )
        self.genre_ai_button.setMenu(self.genre_ai_menu)
        self.genre_ai_menu.aboutToShow.connect(self._sync_genre_ai_menu)

        # Retain the original command buttons as stable programmatic controls.
        # Their visible entry points are the compact menus above.
        for command_button in (
            self.relocate_folder_button,
            self.audit_button,
            self.refresh_button,
            self.install_genre_model_button,
            self.classify_genres_button,
        ):
            command_button.setParent(self)
            command_button.hide()

        library_toolbar.addWidget(self.location_combo, 1)
        library_toolbar.addWidget(self.add_folder_button)
        library_toolbar.addWidget(self.scan_button)
        library_toolbar.addWidget(self.library_tools_button)
        library_toolbar.addWidget(self.genre_ai_button)
        layout.addLayout(library_toolbar)

        playback_toolbar = QHBoxLayout()
        playback_toolbar.setSpacing(9)
        self.play_button = QPushButton("▶  Play Selected")
        self.play_button.setObjectName("playSelectedButton")
        self.play_button.clicked.connect(self._play_selected)
        self.create_playlist_button = QPushButton("+ New Playlist")
        self.create_playlist_button.setObjectName("createPlaylistButton")
        self.create_playlist_button.clicked.connect(self._create_playlist)
        self.playlist_combo = QComboBox()
        self.playlist_combo.setObjectName("musicPlaylistCombo")
        self.playlist_combo.setMinimumWidth(180)
        self.playlist_combo.currentIndexChanged.connect(self._on_playlist_selection_changed)
        self.add_to_playlist_button = QPushButton("Add Selected")
        self.add_to_playlist_button.setObjectName("addToPlaylistButton")
        self.add_to_playlist_button.clicked.connect(self._add_selected_to_playlist)
        playback_toolbar.addWidget(self.play_button)
        playback_toolbar.addWidget(self.create_playlist_button)
        playback_toolbar.addWidget(self.playlist_combo, 1)
        playback_toolbar.addWidget(self.add_to_playlist_button)
        queue_actions = QHBoxLayout()
        queue_actions.setSpacing(9)
        self.add_to_queue_button = QPushButton("Add to Queue")
        self.add_to_queue_button.setObjectName("addToQueueButton")
        self.add_to_queue_button.setToolTip(
            "Append the selected tracks after the existing playback queue."
        )
        self.add_to_queue_button.setEnabled(False)
        self.add_to_queue_button.clicked.connect(self._add_selected_to_queue)
        self.play_next_button = QPushButton("Play Next")
        self.play_next_button.setObjectName("playNextButton")
        self.play_next_button.setToolTip(
            "Insert the selected tracks immediately after the current track."
        )
        self.play_next_button.setEnabled(False)
        self.play_next_button.clicked.connect(self._play_selected_next)
        playback_toolbar.addWidget(self.add_to_queue_button)
        playback_toolbar.addWidget(self.play_next_button)
        playback_toolbar.addStretch(1)
        layout.addLayout(playback_toolbar)

        playlist_actions = QHBoxLayout()
        playlist_actions.setSpacing(9)
        self.play_playlist_button = QPushButton("Play Playlist")
        self.play_playlist_button.setObjectName("playPlaylistButton")
        self.play_playlist_button.setEnabled(False)
        self.play_playlist_button.clicked.connect(self._play_selected_playlist)
        self.move_playlist_track_up_button = QPushButton("Move Up")
        self.move_playlist_track_up_button.setObjectName("movePlaylistTrackUpButton")
        self.move_playlist_track_up_button.setEnabled(False)
        self.move_playlist_track_up_button.clicked.connect(lambda: self._move_selected_playlist_track(-1))
        self.move_playlist_track_down_button = QPushButton("Move Down")
        self.move_playlist_track_down_button.setObjectName("movePlaylistTrackDownButton")
        self.move_playlist_track_down_button.setEnabled(False)
        self.move_playlist_track_down_button.clicked.connect(lambda: self._move_selected_playlist_track(1))
        self.remove_from_playlist_button = QPushButton("Remove Selected")
        self.remove_from_playlist_button.setObjectName("removeFromPlaylistButton")
        self.remove_from_playlist_button.setEnabled(False)
        self.remove_from_playlist_button.clicked.connect(self._remove_selected_from_playlist)
        self.rename_playlist_button = QPushButton("Rename Playlist")
        self.rename_playlist_button.setObjectName("renamePlaylistButton")
        self.rename_playlist_button.setEnabled(False)
        self.rename_playlist_button.clicked.connect(self._rename_selected_playlist)
        self.edit_playlist_description_button = QPushButton("Edit Description")
        self.edit_playlist_description_button.setObjectName("editPlaylistDescriptionButton")
        self.edit_playlist_description_button.setEnabled(False)
        self.edit_playlist_description_button.clicked.connect(
            self._edit_selected_playlist_description
        )
        self.delete_playlist_button = QPushButton("Delete Playlist")
        self.delete_playlist_button.setObjectName("deletePlaylistButton")
        self.delete_playlist_button.setEnabled(False)
        self.delete_playlist_button.clicked.connect(self._delete_selected_playlist)
        playlist_actions.addWidget(self.play_playlist_button)
        playlist_actions.addWidget(self.move_playlist_track_up_button)
        playlist_actions.addWidget(self.move_playlist_track_down_button)
        playlist_actions.addWidget(self.remove_from_playlist_button)
        playlist_actions.addWidget(self.rename_playlist_button)
        playlist_actions.addWidget(self.edit_playlist_description_button)
        playlist_actions.addWidget(self.delete_playlist_button)
        playlist_actions.addStretch(1)
        playlist_file_actions = QHBoxLayout()
        playlist_file_actions.setSpacing(9)
        self.import_playlist_button = QPushButton("Import Playlist")
        self.import_playlist_button.setObjectName("importPlaylistButton")
        self.import_playlist_button.clicked.connect(self._import_playlist_file)
        self.export_playlist_button = QPushButton("Export Playlist")
        self.export_playlist_button.setObjectName("exportPlaylistButton")
        self.export_playlist_button.setEnabled(False)
        self.export_playlist_button.clicked.connect(self._export_selected_playlist)

        self.backup_playlists_button = QPushButton("Back Up Playlists")
        self.backup_playlists_button.setObjectName("backupPlaylistsButton")
        self.backup_playlists_button.setEnabled(False)
        self.backup_playlists_button.clicked.connect(self._back_up_playlists)
        self.restore_playlists_button = QPushButton("Restore Playlists")
        self.restore_playlists_button.setObjectName("restorePlaylistsButton")
        self.restore_playlists_button.clicked.connect(self._restore_playlists)
        self.manage_smart_playlists_button = QPushButton("Smart Playlists")
        self.manage_smart_playlists_button.setObjectName("manageSmartPlaylistsButton")
        self.manage_smart_playlists_button.clicked.connect(self._manage_smart_playlists)
        playlist_file_actions.addWidget(self.import_playlist_button)
        playlist_file_actions.addWidget(self.export_playlist_button)
        playlist_file_actions.addWidget(self.backup_playlists_button)
        playlist_file_actions.addWidget(self.restore_playlists_button)
        playlist_file_actions.addWidget(self.manage_smart_playlists_button)
        playlist_file_actions.addStretch(1)
        self.scan_progress = QProgressBar()
        self.scan_progress.setObjectName("musicScanProgress")
        self.scan_progress.setRange(0, 1)
        self.scan_progress.setValue(0)
        self.scan_progress.setTextVisible(True)
        self.scan_progress.hide()
        layout.addWidget(self.scan_progress)

        self.status_label = QLabel("No music folders added yet.")
        self.status_label.setObjectName("musicStatusLabel")
        layout.addWidget(self.status_label)

        filter_toolbar = QHBoxLayout()
        filter_toolbar.setSpacing(10)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("musicSearchEdit")
        self.search_edit.setPlaceholderText(
            "Search tracks, artists, albums, genres or file paths…"
        )
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMaxLength(500)
        self.search_edit.textChanged.connect(self._apply_track_filters)
        self.search_edit.textChanged.connect(self._schedule_browse_state_save)

        self.genre_filter_combo = QComboBox()
        self.genre_filter_combo.setObjectName("musicGenreFilterCombo")
        self.genre_filter_combo.setMinimumWidth(170)
        self.genre_filter_combo.addItem("All genres", None)
        self.genre_filter_combo.currentIndexChanged.connect(self._apply_track_filters)
        self.genre_filter_combo.currentIndexChanged.connect(self._schedule_browse_state_save)

        self.track_count_label = QLabel("Showing 0 of 0 tracks")
        self.track_count_label.setObjectName("musicTrackCountLabel")
        self.clear_browse_filter_button = QPushButton("Clear artist / album")
        self.clear_browse_filter_button.setObjectName("clearMusicBrowseFilterButton")
        self.clear_browse_filter_button.setEnabled(False)
        self.clear_browse_filter_button.clicked.connect(self._clear_browse_filter)
        self.reset_filters_button = QPushButton("Reset Filters")
        self.reset_filters_button.setObjectName("resetMusicFiltersButton")
        self.reset_filters_button.setToolTip(
            "Clear search, genre and artist or album filters, then return to Tracks."
        )
        self.reset_filters_button.clicked.connect(self._reset_browse_filters)
        filter_toolbar.addWidget(self.search_edit, 1)
        filter_toolbar.addWidget(self.genre_filter_combo)
        filter_toolbar.addWidget(self.clear_browse_filter_button)
        filter_toolbar.addWidget(self.reset_filters_button)
        filter_toolbar.addWidget(self.track_count_label)
        layout.addLayout(filter_toolbar)

        self.browse_tabs = QTabWidget()
        self.browse_tabs.setObjectName("musicBrowseTabs")

        tracks_frame = QFrame()
        tracks_frame.setObjectName("musicTableFrame")
        tracks_layout = QVBoxLayout(tracks_frame)
        tracks_layout.setContentsMargins(12, 12, 12, 12)
        self.tracks_hint_label = QLabel(
            "Double click a track to play it. Select multiple rows to build a playlist."
        )
        self.tracks_hint_label.setObjectName("musicBrowseHintLabel")
        tracks_layout.addWidget(self.tracks_hint_label)
        self.tracks_empty_label = QLabel()
        self.tracks_empty_label.setObjectName("musicEmptyStateLabel")
        self.tracks_empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tracks_empty_label.hide()
        tracks_layout.addWidget(self.tracks_empty_label)
        self.tracks_table = QTableWidget(0, 6)
        self.tracks_table.setObjectName("tracksTable")
        self.tracks_table.setHorizontalHeaderLabels(
            ["Track", "Artist", "Album", "Genre", "Duration", "Format"]
        )
        self.tracks_table.setAlternatingRowColors(True)
        self.tracks_table.setShowGrid(False)
        self.tracks_table.setWordWrap(False)
        self.tracks_table.setSortingEnabled(True)
        self.tracks_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tracks_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.tracks_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tracks_table.cellDoubleClicked.connect(self._play_row)
        self.tracks_table.selectionModel().selectionChanged.connect(
            self._update_queue_action_state
        )
        self.tracks_table.verticalHeader().setVisible(False)
        tracks_header = self.tracks_table.horizontalHeader()
        tracks_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 170), (2, 170), (3, 145), (4, 88), (5, 90)):
            tracks_header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.Interactive
            )
            tracks_header.resizeSection(column, width)
        tracks_layout.addWidget(self.tracks_table)
        self._tracks_tab_index = self.browse_tabs.addTab(tracks_frame, "Tracks")

        albums_frame = QFrame()
        albums_frame.setObjectName("musicTableFrame")
        albums_layout = QVBoxLayout(albums_frame)
        albums_layout.setContentsMargins(12, 12, 12, 12)
        self.albums_hint_label = QLabel(
            "Double click an album to see its tracks. Cover art is read from your local cache."
        )
        self.albums_hint_label.setObjectName("musicBrowseHintLabel")
        albums_layout.addWidget(self.albums_hint_label)
        album_actions = QHBoxLayout()
        album_actions.setSpacing(9)
        self.play_album_button = QPushButton("▶  Play Album")
        self.play_album_button.setObjectName("playAlbumButton")
        self.play_album_button.setEnabled(False)
        self.play_album_button.setToolTip(
            "Play every available track in disc and track order, ignoring the current search and genre filters."
        )
        self.play_album_button.clicked.connect(self._play_selected_album)
        self.add_album_to_queue_button = QPushButton("Add to Queue")
        self.add_album_to_queue_button.setObjectName("addAlbumToQueueButton")
        self.add_album_to_queue_button.setToolTip(
            "Append the selected album in disc and track order after the current queue."
        )
        self.add_album_to_queue_button.setEnabled(False)
        self.add_album_to_queue_button.clicked.connect(self._add_selected_album_to_queue)
        self.play_album_next_button = QPushButton("Play Next")
        self.play_album_next_button.setObjectName("playAlbumNextButton")
        self.play_album_next_button.setToolTip(
            "Insert the selected album in disc and track order immediately after the current track."
        )
        self.play_album_next_button.setEnabled(False)
        self.play_album_next_button.clicked.connect(self._play_selected_album_next)
        self.add_album_to_playlist_button = QPushButton("Add Album to Playlist")
        self.add_album_to_playlist_button.setObjectName("addAlbumToPlaylistButton")
        self.add_album_to_playlist_button.setEnabled(False)
        self.add_album_to_playlist_button.setToolTip(
            "Add every available track from the selected album, in disc and track order, to the selected playlist."
        )
        self.add_album_to_playlist_button.clicked.connect(self._add_selected_album_to_playlist)
        album_actions.addWidget(self.play_album_button)
        album_actions.addWidget(self.add_album_to_queue_button)
        album_actions.addWidget(self.play_album_next_button)
        album_actions.addWidget(self.add_album_to_playlist_button)
        album_actions.addStretch(1)
        albums_layout.addLayout(album_actions)
        self.albums_empty_label = QLabel()
        self.albums_empty_label.setObjectName("musicEmptyStateLabel")
        self.albums_empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.albums_empty_label.hide()
        albums_layout.addWidget(self.albums_empty_label)
        self.albums_table = QTableWidget(0, 4)
        self.albums_table.setObjectName("musicAlbumsTable")
        self.albums_table.setHorizontalHeaderLabels(["Album", "Album Artist", "Year", "Tracks"])
        self.albums_table.setAlternatingRowColors(True)
        self.albums_table.setSortingEnabled(True)
        self.albums_table.setIconSize(QSize(64, 64))
        self.albums_table.setShowGrid(False)
        self.albums_table.setWordWrap(False)
        self.albums_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.albums_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.albums_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.albums_table.cellDoubleClicked.connect(self._browse_album_row)
        self.albums_table.selectionModel().selectionChanged.connect(
            self._update_album_action_state
        )
        self.albums_table.verticalHeader().setVisible(False)
        albums_header = self.albums_table.horizontalHeader()
        albums_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        albums_header.resizeSection(0, 300)
        albums_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        albums_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        albums_header.resizeSection(2, 88)
        albums_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        albums_header.resizeSection(3, 78)
        albums_layout.addWidget(self.albums_table)
        self._albums_tab_index = self.browse_tabs.addTab(albums_frame, "Albums")

        artists_frame = QFrame()
        artists_frame.setObjectName("musicTableFrame")
        artists_layout = QVBoxLayout(artists_frame)
        artists_layout.setContentsMargins(12, 12, 12, 12)
        self.artists_hint_label = QLabel(
            "Double click an artist to browse their tracks. Album counts use album artist metadata."
        )
        self.artists_hint_label.setObjectName("musicBrowseHintLabel")
        artists_layout.addWidget(self.artists_hint_label)
        artist_actions = QHBoxLayout()
        artist_actions.setSpacing(9)
        self.play_artist_button = QPushButton("▶  Play Artist")
        self.play_artist_button.setObjectName("playArtistButton")
        self.play_artist_button.setEnabled(False)
        self.play_artist_button.setToolTip(
            "Play the selected artist's full collection in release year, album, disc and track order, ignoring current filters."
        )
        self.play_artist_button.clicked.connect(self._play_selected_artist)
        self.add_artist_to_queue_button = QPushButton("Add to Queue")
        self.add_artist_to_queue_button.setObjectName("addArtistToQueueButton")
        self.add_artist_to_queue_button.setToolTip(
            "Append the selected artist collection in release and track order after the current queue."
        )
        self.add_artist_to_queue_button.setEnabled(False)
        self.add_artist_to_queue_button.clicked.connect(self._add_selected_artist_to_queue)
        self.play_artist_next_button = QPushButton("Play Next")
        self.play_artist_next_button.setObjectName("playArtistNextButton")
        self.play_artist_next_button.setToolTip(
            "Insert the selected artist collection in release and track order immediately after the current track."
        )
        self.play_artist_next_button.setEnabled(False)
        self.play_artist_next_button.clicked.connect(self._play_selected_artist_next)
        self.add_artist_to_playlist_button = QPushButton("Add Artist to Playlist")
        self.add_artist_to_playlist_button.setObjectName("addArtistToPlaylistButton")
        self.add_artist_to_playlist_button.setEnabled(False)
        self.add_artist_to_playlist_button.setToolTip(
            "Add the selected artist's full collection to the selected playlist in release year, album, disc and track order."
        )
        self.add_artist_to_playlist_button.clicked.connect(self._add_selected_artist_to_playlist)
        artist_actions.addWidget(self.play_artist_button)
        artist_actions.addWidget(self.add_artist_to_queue_button)
        artist_actions.addWidget(self.play_artist_next_button)
        artist_actions.addWidget(self.add_artist_to_playlist_button)
        artist_actions.addStretch(1)
        artists_layout.addLayout(artist_actions)
        self.artists_empty_label = QLabel()
        self.artists_empty_label.setObjectName("musicEmptyStateLabel")
        self.artists_empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.artists_empty_label.hide()
        artists_layout.addWidget(self.artists_empty_label)
        self.artists_table = QTableWidget(0, 3)
        self.artists_table.setObjectName("musicArtistsTable")
        self.artists_table.setHorizontalHeaderLabels(["Artist", "Albums", "Tracks"])
        self.artists_table.setAlternatingRowColors(True)
        self.artists_table.setShowGrid(False)
        self.artists_table.setWordWrap(False)
        self.artists_table.setSortingEnabled(True)
        self.artists_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.artists_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.artists_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.artists_table.cellDoubleClicked.connect(self._browse_artist_row)
        self.artists_table.selectionModel().selectionChanged.connect(
            self._update_artist_action_state
        )
        self.artists_table.verticalHeader().setVisible(False)
        artists_header = self.artists_table.horizontalHeader()
        artists_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        artists_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        artists_header.resizeSection(1, 96)
        artists_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        artists_header.resizeSection(2, 96)
        artists_layout.addWidget(self.artists_table)
        self._artists_tab_index = self.browse_tabs.addTab(artists_frame, "Artists")

        playlist_frame = QFrame()
        playlist_frame.setObjectName("musicTableFrame")
        playlist_layout = QVBoxLayout(playlist_frame)
        playlist_layout.setContentsMargins(12, 12, 12, 12)
        playlist_layout.addLayout(playlist_actions)
        playlist_layout.addLayout(playlist_file_actions)
        self.playlist_tracks_hint_label = QLabel(
            "Select a playlist above. Double click a track to play from that position, or use Move Up and Move Down to change its order."
        )
        self.playlist_tracks_hint_label.setObjectName("musicBrowseHintLabel")
        self.playlist_tracks_hint_label.setWordWrap(True)
        playlist_layout.addWidget(self.playlist_tracks_hint_label)
        self.playlist_description_label = QLabel(
            "Select a playlist to view its description."
        )
        self.playlist_description_label.setObjectName("playlistDescriptionLabel")
        self.playlist_description_label.setWordWrap(True)
        playlist_layout.addWidget(self.playlist_description_label)
        self.playlist_tracks_empty_label = QLabel(
            "Create or select a playlist to browse its tracks."
        )
        self.playlist_tracks_empty_label.setObjectName("musicEmptyStateLabel")
        self.playlist_tracks_empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        playlist_layout.addWidget(self.playlist_tracks_empty_label)
        self.playlist_tracks_table = QTableWidget(0, 4)
        self.playlist_tracks_table.setObjectName("musicPlaylistTracksTable")
        self.playlist_tracks_table.setHorizontalHeaderLabels(["#", "Track", "Artist", "Album"])
        self.playlist_tracks_table.setAlternatingRowColors(True)
        self.playlist_tracks_table.setShowGrid(False)
        self.playlist_tracks_table.setWordWrap(False)
        self.playlist_tracks_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.playlist_tracks_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.playlist_tracks_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.playlist_tracks_table.cellDoubleClicked.connect(self._play_selected_playlist_row)
        self.playlist_tracks_table.selectionModel().selectionChanged.connect(
            self._update_playlist_action_state
        )
        self.playlist_tracks_table.verticalHeader().setVisible(False)
        playlist_header = self.playlist_tracks_table.horizontalHeader()
        playlist_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        playlist_header.resizeSection(0, 58)
        playlist_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        playlist_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        playlist_header.resizeSection(2, 180)
        playlist_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        playlist_header.resizeSection(3, 180)
        playlist_layout.addWidget(self.playlist_tracks_table)
        self._playlist_tab_index = self.browse_tabs.addTab(playlist_frame, "Playlist")

        self.browse_tabs.currentChanged.connect(self._schedule_browse_state_save)
        layout.addWidget(self.browse_tabs, 1)

    def _apply_styles(self) -> None:
        apply_workspace_theme(self, "music")

    def _sync_library_tools_menu(self) -> None:
        """Mirror current worker and location state into the library command menu."""

        self.relocate_folder_action.setEnabled(self.relocate_folder_button.isEnabled())
        self.audit_library_action.setEnabled(self.audit_button.isEnabled())
        self.refresh_library_action.setEnabled(self.refresh_button.isEnabled())

    def _sync_genre_ai_menu(self) -> None:
        """Keep optional Genre AI menu labels and availability aligned with setup state."""

        self.install_genre_model_action.setText(self.install_genre_model_button.text())
        self.install_genre_model_action.setToolTip(
            self.install_genre_model_button.toolTip()
        )
        self.install_genre_model_action.setEnabled(
            self.install_genre_model_button.isEnabled()
        )
        self.classify_missing_genres_action.setEnabled(
            self.classify_genres_button.isEnabled()
        )
        self.classify_missing_genres_action.setToolTip(
            self.classify_genres_button.toolTip()
        )

    def _refresh_genre_ai_controls(self) -> None:
        dependencies_ready = self.genre_model_manager.dependencies_available()
        model_ready = dependencies_ready and self.genre_model_manager.is_installed()
        if not dependencies_ready:
            self.install_genre_model_button.setText("Set Up Genre AI")
            self.install_genre_model_button.setToolTip(
                'Install the optional offline AI dependencies with: '
                'python -m pip install -e ".[dev,genre-ai]"'
            )
        elif model_ready:
            self.install_genre_model_button.setText("AI Model Ready")
            self.install_genre_model_button.setToolTip(
                "The local music genre model is installed and can run offline."
            )
        else:
            self.install_genre_model_button.setText("Download AI Model (~776 MB)")
            self.install_genre_model_button.setToolTip(
                "Download the model once. Genre classification runs locally afterwards."
            )
        idle = (
            self._active_worker is None
            and self._active_audit_worker is None
            and self._active_model_worker is None
            and self._active_genre_worker is None
        )
        self.install_genre_model_button.setEnabled(idle)
        self.audit_button.setEnabled(idle)
        self.classify_genres_button.setEnabled(
            model_ready and self.location_combo.count() > 0 and idle
        )
        self._sync_genre_ai_menu()

    def _install_genre_model(self) -> None:
        if (
            self._active_worker is not None
            or self._active_audit_worker is not None
            or self._active_model_worker is not None
            or self._active_genre_worker is not None
        ):
            return
        if not self.genre_model_manager.dependencies_available():
            QMessageBox.information(
                self,
                "Set up Genre AI",
                'The optional local inference packages are not installed yet. '
                'Run this command in your activated MeloReel environment, then restart the app:\n\n'
                'python -m pip install -e ".[dev,genre-ai]"',
            )
            return
        if self.genre_model_manager.is_installed():
            self._refresh_genre_ai_controls()
            return

        self._active_model_worker = GenreModelInstallWorker(self.genre_model_manager)
        self._active_model_worker.signals.finished.connect(self._on_genre_model_installed)
        self._active_model_worker.signals.failed.connect(self._on_genre_model_install_failed)
        self.install_genre_model_button.setEnabled(False)
        self.classify_genres_button.setEnabled(False)
        self.audit_button.setEnabled(False)
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setFormat("Downloading the local genre model…")
        self.scan_progress.show()
        self.status_label.setText(
            f"Downloading {MODEL_SIZE_NOTE}. This is a one-time setup; classification will work offline afterwards."
        )
        self.thread_pool.start(self._active_model_worker)

    def _on_genre_model_installed(self, model_path: str) -> None:
        self._active_model_worker = None
        self.scan_progress.hide()
        self._refresh_genre_ai_controls()
        self.status_label.setText(
            f"Local genre model installed. Ready to classify tracks without embedded genre tags."
        )

    def _on_genre_model_install_failed(self, message: str) -> None:
        self._active_model_worker = None
        self.scan_progress.hide()
        self._refresh_genre_ai_controls()
        self.status_label.setText("Genre model installation failed.")
        QMessageBox.warning(self, "Genre model installation failed", message)

    def _classify_missing_genres(self) -> None:
        if (
            self._active_worker is not None
            or self._active_audit_worker is not None
            or self._active_model_worker is not None
            or self._active_genre_worker is not None
        ):
            return
        if not self.genre_model_manager.is_installed():
            self._refresh_genre_ai_controls()
            QMessageBox.information(
                self, "Genre model not installed", "Install the local AI model before classifying genres."
            )
            return

        location_id = self.location_combo.currentData()
        self._active_genre_worker = GenreClassificationWorker(
            self.service.database,
            self.genre_model_manager.model_directory,
            int(location_id) if location_id is not None else None,
        )
        self._active_genre_worker.signals.progress.connect(self._on_genre_classification_progress)
        self._active_genre_worker.signals.finished.connect(self._on_genre_classification_finished)
        self._active_genre_worker.signals.failed.connect(self._on_genre_classification_failed)
        self.install_genre_model_button.setEnabled(False)
        self.classify_genres_button.setEnabled(False)
        self.audit_button.setEnabled(False)
        self.scan_button.setEnabled(False)
        self.add_folder_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setFormat("Analysing music excerpts locally…")
        self.scan_progress.show()
        self.status_label.setText("Loading the local model and finding tracks that need genre classification…")
        self.thread_pool.start(self._active_genre_worker)

    def _on_genre_classification_progress(self, progress) -> None:
        self.scan_progress.setRange(0, max(progress.total, 1))
        self.scan_progress.setValue(progress.current)
        self.scan_progress.setFormat(
            f"Classifying genres {progress.current:,} of {progress.total:,}"
        )
        self.status_label.setText(f"Analysing: {progress.path.name}")

    def _on_genre_classification_finished(self, result) -> None:
        self._active_genre_worker = None
        self.scan_progress.hide()
        self.scan_button.setEnabled(self.location_combo.count() > 0)
        self.add_folder_button.setEnabled(True)
        self.refresh_button.setEnabled(True)
        self._refresh_genre_ai_controls()
        self._refresh_tracks()
        self._refresh_playlists()
        self.status_label.setText(
            f"Genre analysis complete: {result.classified:,} classified, "
            f"{result.no_match:,} no confident match, {result.skipped:,} skipped, "
            f"{result.failed:,} failed."
        )
        if result.errors:
            logger.warning("Genre classification completed with %s issue(s).", len(result.errors))

    def _on_genre_classification_failed(self, message: str) -> None:
        self._active_genre_worker = None
        self.scan_progress.hide()
        self.scan_button.setEnabled(self.location_combo.count() > 0)
        self.add_folder_button.setEnabled(True)
        self.refresh_button.setEnabled(True)
        self._refresh_genre_ai_controls()
        self.status_label.setText("Genre classification failed.")
        QMessageBox.warning(self, "Genre classification failed", message)

    def _refresh_locations(self, preferred_id: int | None = None) -> None:
        current_id = preferred_id if preferred_id is not None else self.location_combo.currentData()
        locations = self.service.list_locations()
        self.location_combo.blockSignals(True)
        self.location_combo.clear()
        for location_id, path in locations:
            self.location_combo.addItem(path, location_id)
        selected_index = self.location_combo.findData(current_id)
        if selected_index >= 0:
            self.location_combo.setCurrentIndex(selected_index)
        self.location_combo.blockSignals(False)
        self.relocate_folder_button.setEnabled(
            self.location_combo.currentData() is not None
            and self._active_worker is None
            and self._active_audit_worker is None
            and self._active_model_worker is None
            and self._active_genre_worker is None
        )
        self.scan_button.setEnabled(bool(locations))
        if not locations:
            self.status_label.setText("No music folders added yet. Select Add Music Folder to begin.")

    def _refresh_library_views(self) -> None:
        self._refresh_tracks()
        self._refresh_playlists()

    def _refresh_tracks(self) -> None:
        location_id = self.location_combo.currentData()
        items = self.service.list_tracks(location_id=location_id) if location_id is not None else []
        self._populate_tracks(items)

    def _populate_tracks(self, tracks: list[TrackListItem]) -> None:
        """Replace the current folder snapshot and rebuild available genre filters."""

        self._all_tracks = list(tracks)
        self._artwork_icon_cache.clear()
        self._tracks_by_id = {track.id: track for track in self._all_tracks}
        self._search_index_by_id = {
            track.id: " ".join(
                (
                    track.title,
                    track.artist,
                    track.album,
                    track.album_artist or "",
                    track.genres,
                    track.path,
                    track.mime_type or "",
                    track.codec or "",
                    str(track.release_year or ""),
                )
            ).casefold()
            for track in self._all_tracks
        }
        self._genre_keys_by_id = {
            track.id: frozenset(
                genre.strip()
                for genre in track.genres.split(",")
                if genre.strip()
            )
            for track in self._all_tracks
        }
        self._update_collection_summary()
        self._browse_filter = None
        self.clear_browse_filter_button.setEnabled(False)

        selected_genre = (
            self._saved_browse_state.genre_filter
            if self._restoring_browse_state
            else self.genre_filter_combo.currentData()
        )
        self.genre_filter_combo.blockSignals(True)
        self.genre_filter_combo.clear()
        self.genre_filter_combo.addItem("All genres", None)
        self.genre_filter_combo.addItem("Unclassified", "__unclassified__")
        genres = sorted(
            {
                genre.strip()
                for track in self._all_tracks
                for genre in track.genres.split(",")
                if genre.strip()
            },
            key=str.casefold,
        )
        for genre in genres:
            self.genre_filter_combo.addItem(genre, genre)
        selected_index = self.genre_filter_combo.findData(selected_genre)
        self.genre_filter_combo.setCurrentIndex(max(selected_index, 0))
        self.genre_filter_combo.blockSignals(False)

        self._apply_track_filters()

    def _artwork_icon(self, artwork_path: str | None) -> QIcon:
        """Return a cached local artwork icon, including cached missing-file results."""

        if not artwork_path:
            return QIcon()
        if artwork_path not in self._artwork_icon_cache:
            self._artwork_icon_cache[artwork_path] = (
                QIcon(artwork_path) if Path(artwork_path).is_file() else QIcon()
            )
        return self._artwork_icon_cache[artwork_path]

    def _schedule_browse_state_save(self, *_args) -> None:
        """Debounce preference writes while the user types or changes browse tabs."""

        if not self._restoring_browse_state:
            self._browse_state_save_timer.start()

    def _save_browse_state(self) -> None:
        """Persist the current Music browser controls without touching library data."""

        if self._restoring_browse_state:
            return
        tab_keys = {
            self._tracks_tab_index: "tracks",
            self._albums_tab_index: "albums",
            self._artists_tab_index: "artists",
            self._playlist_tab_index: "playlist",
        }
        state = MusicBrowseState(
            location_id=self.location_combo.currentData(),
            search_text=self.search_edit.text(),
            genre_filter=self.genre_filter_combo.currentData(),
            active_tab=tab_keys.get(self.browse_tabs.currentIndex(), "tracks"),
        )
        try:
            self.browse_state_service.save(state)
        except Exception:
            logger.exception("Could not save Music browsing state")

    def _reset_browse_filters(self) -> None:
        """Clear search scopes and return to the unfiltered Tracks view."""

        self.search_edit.clear()
        self.genre_filter_combo.setCurrentIndex(0)
        self._clear_browse_filter()
        self.browse_tabs.setCurrentIndex(self._tracks_tab_index)
        self._schedule_browse_state_save()

    def _update_collection_summary(self) -> None:
        """Show the scope of the selected library folder independently of filters."""

        artists = {
            (track.artist.strip() or "Unknown Artist").casefold()
            for track in self._all_tracks
        }
        albums = {
            (
                (track.album_artist or track.artist or "Unknown Artist").strip().casefold(),
                (track.album.strip() or "Unknown Album").casefold(),
            )
            for track in self._all_tracks
        }
        genres = {
            genre.strip().casefold()
            for track in self._all_tracks
            for genre in track.genres.split(",")
            if genre.strip()
        }
        self.collection_summary_label.setText(
            f"{len(self._all_tracks):,} tracks  ·  {len(artists):,} artists  ·  "
            f"{len(albums):,} albums  ·  {len(genres):,} genres"
        )
        self.collection_summary_label.setToolTip(
            "Counts reflect the selected music folder before search and genre filters."
        )

    def _apply_track_filters(self, *_args) -> None:
        """Apply search and genre filters, then any exact artist or album scope."""

        query = self.search_edit.text().strip().casefold()
        selected_genre = self.genre_filter_combo.currentData()
        matching: list[TrackListItem] = []

        for track in self._all_tracks:
            track_genres = self._genre_keys_by_id.get(track.id, frozenset())
            if selected_genre == "__unclassified__" and track_genres:
                continue
            if (
                selected_genre not in (None, "__unclassified__")
                and selected_genre not in track_genres
            ):
                continue
            if query and query not in self._search_index_by_id.get(track.id, ""):
                continue
            matching.append(track)

        # Artist and album browsers reflect the search and genre controls, but remain
        # available while an exact artist or album is open in the Tracks tab.
        self._populate_collection_views(matching)

        filtered = matching
        if self._browse_filter:
            scope = self._browse_filter
            if scope[0] == "artist":
                artist_key = scope[1]
                filtered = [
                    track for track in matching
                    if track.artist.strip().casefold() == artist_key
                ]
            elif scope[0] == "album":
                album_artist_key, album_key = scope[1], scope[2]
                filtered = [
                    track for track in matching
                    if (track.album_artist or track.artist or "Unknown Artist").strip().casefold()
                    == album_artist_key
                    and (track.album.strip() or "Unknown Album").casefold() == album_key
                ]

        header = self.tracks_table.horizontalHeader()
        sort_column = max(header.sortIndicatorSection(), 0)
        sort_order = header.sortIndicatorOrder()
        self.tracks_table.setUpdatesEnabled(False)
        self.tracks_table.setSortingEnabled(False)
        self.tracks_table.setRowCount(len(filtered))
        for row, track in enumerate(filtered):
            title_item = QTableWidgetItem(track.title)
            title_item.setToolTip(track.path)
            title_item.setData(Qt.ItemDataRole.UserRole, track.id)
            artwork_icon = self._artwork_icon(track.artwork_path)
            if not artwork_icon.isNull():
                title_item.setIcon(artwork_icon)
            cells = [
                title_item,
                QTableWidgetItem(track.artist),
                QTableWidgetItem(track.album),
                QTableWidgetItem(track.genres or "Unclassified"),
                QTableWidgetItem(_format_duration(track.duration_seconds)),
                QTableWidgetItem(_format_format(track.mime_type, track.path, track.codec)),
            ]
            if track.genre_tooltip:
                cells[3].setToolTip(track.genre_tooltip)
            for column, item in enumerate(cells):
                self.tracks_table.setItem(row, column, item)

        self.tracks_table.setSortingEnabled(True)
        self.tracks_table.sortItems(sort_column, sort_order)
        self.tracks_table.setUpdatesEnabled(True)
        self.tracks_table.viewport().update()
        if filtered:
            self.tracks_empty_label.hide()
        else:
            self.tracks_empty_label.setText(
                "No tracks match the current filters."
                if self._all_tracks
                else "No tracks indexed yet. Add a music folder and scan it to begin."
            )
            self.tracks_empty_label.show()

        count_text = f"Showing {len(filtered):,} of {len(self._all_tracks):,} tracks"
        if self._browse_filter:
            if self._browse_filter[0] == "artist":
                artist = next(
                    (
                        track.artist for track in matching
                        if track.artist.strip().casefold() == self._browse_filter[1]
                    ),
                    self._browse_filter[1],
                )
                count_text += f" · Artist: {artist}"
            else:
                album = next(
                    (
                        track.album for track in matching
                        if (track.album.strip() or "Unknown Album").casefold() == self._browse_filter[2]
                    ),
                    self._browse_filter[2],
                )
                count_text += f" · Album: {album}"
        self.track_count_label.setText(count_text)
        self.browse_tabs.setTabText(
            self._tracks_tab_index, f"Tracks ({len(filtered):,})"
        )
        self.clear_browse_filter_button.setEnabled(self._browse_filter is not None)

    def _populate_collection_views(self, tracks: list[TrackListItem]) -> None:
        """Build searchable artist and album summaries from the in-memory snapshot."""

        artist_groups: dict[str, list[TrackListItem]] = {}
        artist_labels: dict[str, str] = {}
        album_groups: dict[tuple[str, str], list[TrackListItem]] = {}
        album_labels: dict[tuple[str, str], tuple[str, str]] = {}
        album_years: dict[tuple[str, str], int | None] = {}
        album_artwork: dict[tuple[str, str], str | None] = {}

        for track in tracks:
            artist_name = track.artist.strip() or "Unknown Artist"
            artist_key = artist_name.casefold()
            artist_labels.setdefault(artist_key, artist_name)
            artist_groups.setdefault(artist_key, []).append(track)

            album_artist = (track.album_artist or track.artist or "Unknown Artist").strip()
            album_title = track.album.strip() or "Unknown Album"
            album_key = (album_artist.casefold(), album_title.casefold())
            album_labels.setdefault(album_key, (album_title, album_artist))
            album_groups.setdefault(album_key, []).append(track)

            year = track.release_year
            if album_key not in album_years or album_years[album_key] is None:
                album_years[album_key] = year
            if album_key not in album_artwork or album_artwork[album_key] is None:
                album_artwork[album_key] = track.artwork_path

        artist_sort_column = max(self.artists_table.horizontalHeader().sortIndicatorSection(), 0)
        artist_sort_order = self.artists_table.horizontalHeader().sortIndicatorOrder()
        self.artists_table.setUpdatesEnabled(False)
        self.artists_table.setSortingEnabled(False)
        self.artists_table.setRowCount(len(artist_groups))
        for row, key in enumerate(sorted(artist_groups, key=lambda item: artist_labels[item].casefold())):
            group = artist_groups[key]
            album_keys = {
                (
                    (track.album_artist or track.artist or "Unknown Artist").strip().casefold(),
                    (track.album.strip() or "Unknown Album").casefold(),
                )
                for track in group
            }
            name_item = QTableWidgetItem(artist_labels[key])
            name_item.setData(Qt.ItemDataRole.UserRole, key)
            albums_item = QTableWidgetItem(str(len(album_keys)))
            albums_item.setData(Qt.ItemDataRole.DisplayRole, len(album_keys))
            tracks_item = QTableWidgetItem(str(len(group)))
            tracks_item.setData(Qt.ItemDataRole.DisplayRole, len(group))
            for column, item in enumerate((name_item, albums_item, tracks_item)):
                self.artists_table.setItem(row, column, item)
            self.artists_table.setRowHeight(row, 48)
        self.artists_table.setSortingEnabled(True)
        self.artists_table.sortItems(artist_sort_column, artist_sort_order)
        self.artists_table.setUpdatesEnabled(True)
        self.artists_table.viewport().update()
        self.browse_tabs.setTabText(self._artists_tab_index, f"Artists ({len(artist_groups):,})")
        self.artists_empty_label.setVisible(not artist_groups)
        self.artists_empty_label.setText(
            "No artists match the current search and genre filters."
            if self._all_tracks
            else "Artists will appear here after your first music scan."
        )

        album_sort_column = max(self.albums_table.horizontalHeader().sortIndicatorSection(), 0)
        album_sort_order = self.albums_table.horizontalHeader().sortIndicatorOrder()
        self.albums_table.setUpdatesEnabled(False)
        self.albums_table.setSortingEnabled(False)
        self.albums_table.setRowCount(len(album_groups))
        ordered_album_keys = sorted(
            album_groups,
            key=lambda item: (album_labels[item][0].casefold(), album_labels[item][1].casefold()),
        )
        for row, key in enumerate(ordered_album_keys):
            album_title, album_artist = album_labels[key]
            album_item = QTableWidgetItem(album_title)
            album_item.setData(Qt.ItemDataRole.UserRole, key)
            artwork_icon = self._artwork_icon(album_artwork.get(key))
            if not artwork_icon.isNull():
                album_item.setIcon(artwork_icon)
            artist_item = QTableWidgetItem(album_artist)
            year = album_years.get(key)
            year_item = QTableWidgetItem(str(year) if year is not None else "—")
            year_item.setData(Qt.ItemDataRole.UserRole, year if year is not None else 0)
            count_item = QTableWidgetItem(str(len(album_groups[key])))
            count_item.setData(Qt.ItemDataRole.DisplayRole, len(album_groups[key]))
            for column, item in enumerate((album_item, artist_item, year_item, count_item)):
                self.albums_table.setItem(row, column, item)
            self.albums_table.setRowHeight(row, 76)
        self.albums_table.setSortingEnabled(True)
        self.albums_table.sortItems(album_sort_column, album_sort_order)
        self.albums_table.setUpdatesEnabled(True)
        self.albums_table.viewport().update()
        self.browse_tabs.setTabText(self._albums_tab_index, f"Albums ({len(album_groups):,})")
        self.albums_empty_label.setVisible(not album_groups)
        self.albums_empty_label.setText(
            "No albums match the current search and genre filters."
            if self._all_tracks
            else "Albums will appear here after your first music scan."
        )
        self._update_album_action_state()
        self._update_artist_action_state()

    def _selected_album_key(self) -> tuple[str, str] | None:
        """Return the stable grouping key for the selected album row."""

        selected_rows = self.albums_table.selectionModel().selectedRows()
        if not selected_rows:
            return None
        item = self.albums_table.item(selected_rows[0].row(), 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(value, (tuple, list)) or len(value) != 2:
            return None
        return str(value[0]), str(value[1])

    def _selected_album_tracks(self) -> list[TrackListItem]:
        """Return every available track in the selected album's proper sequence."""

        album_key = self._selected_album_key()
        if album_key is None:
            return []
        album_artist_key, album_title_key = album_key
        tracks = [
            track
            for track in self._all_tracks
            if (
                (track.album_artist or track.artist or "Unknown Artist").strip().casefold()
                == album_artist_key
                and (track.album.strip() or "Unknown Album").casefold() == album_title_key
            )
        ]
        tracks.sort(
            key=lambda track: (
                track.disc_number if track.disc_number is not None else 1,
                track.track_number is None,
                track.track_number if track.track_number is not None else 0,
                track.title.casefold(),
                track.path.casefold(),
            )
        )
        return tracks

    def _update_album_action_state(self, *_args) -> None:
        has_album = bool(self._selected_album_tracks())
        self.play_album_button.setEnabled(has_album)
        self.add_album_to_queue_button.setEnabled(has_album)
        self.play_album_next_button.setEnabled(has_album)
        self.add_album_to_playlist_button.setEnabled(
            has_album and self._selected_manual_playlist_id() is not None
        )


    def _play_selected_album(self) -> None:
        tracks = self._selected_album_tracks()
        if not tracks:
            return
        self.playback_controller.play_queue(tracks, 0, preserve_order=True)
        self.status_label.setText(f"Playing album: {tracks[0].album}")

    def _add_selected_album_to_queue(self) -> None:
        self._enqueue_collection_to_queue(
            self._selected_album_tracks(), collection_type="album", play_next=False
        )

    def _play_selected_album_next(self) -> None:
        self._enqueue_collection_to_queue(
            self._selected_album_tracks(), collection_type="album", play_next=True
        )

    def _add_selected_album_to_playlist(self) -> None:
        playlist_id = self._selected_manual_playlist_id()
        tracks = self._selected_album_tracks()
        if playlist_id is None or not tracks:
            self._update_album_action_state()
            return
        try:
            added = self.playlist_service.add_tracks(
                playlist_id, [track.id for track in tracks]
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Could not update playlist", str(exc))
            return
        self._refresh_playlists()
        self.status_label.setText(
            f"Added {added:,} track(s) from {tracks[0].album} to the selected playlist."
            if added
            else f"All tracks from {tracks[0].album} are already in the selected playlist."
        )


    def _selected_artist_key(self) -> str | None:
        """Return the stable grouping key for the selected artist row."""

        selected_rows = self.artists_table.selectionModel().selectedRows()
        if not selected_rows:
            return None
        item = self.artists_table.item(selected_rows[0].row(), 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return str(value) if isinstance(value, str) and value else None

    def _selected_artist_tracks(self) -> list[TrackListItem]:
        """Return the selected artist's full collection in release and track order."""

        artist_key = self._selected_artist_key()
        if artist_key is None:
            return []
        tracks = [
            track
            for track in self._all_tracks
            if (track.artist.strip() or "Unknown Artist").casefold() == artist_key
        ]
        album_years: dict[tuple[str, str], list[int]] = {}
        for track in tracks:
            album_key = (
                (track.album_artist or track.artist or "Unknown Artist").strip().casefold(),
                (track.album.strip() or "Unknown Album").casefold(),
            )
            if track.release_year is not None:
                album_years.setdefault(album_key, []).append(track.release_year)

        resolved_album_years = {
            key: min(years) for key, years in album_years.items()
        }

        def sort_key(track: TrackListItem) -> tuple:
            album_key = (
                (track.album_artist or track.artist or "Unknown Artist").strip().casefold(),
                (track.album.strip() or "Unknown Album").casefold(),
            )
            release_year = resolved_album_years.get(album_key)
            return (
                release_year is None,
                release_year if release_year is not None else 0,
                album_key[1],
                album_key[0],
                track.disc_number if track.disc_number is not None else 1,
                track.track_number is None,
                track.track_number if track.track_number is not None else 0,
                track.title.casefold(),
                track.path.casefold(),
            )

        tracks.sort(key=sort_key)
        return tracks

    def _update_artist_action_state(self, *_args) -> None:
        has_artist = bool(self._selected_artist_tracks())
        self.play_artist_button.setEnabled(has_artist)
        self.add_artist_to_queue_button.setEnabled(has_artist)
        self.play_artist_next_button.setEnabled(has_artist)
        self.add_artist_to_playlist_button.setEnabled(
            has_artist and self._selected_manual_playlist_id() is not None
        )


    def _play_selected_artist(self) -> None:
        tracks = self._selected_artist_tracks()
        if not tracks:
            return
        self.playback_controller.play_queue(tracks, 0, preserve_order=True)
        self.status_label.setText(f"Playing artist: {tracks[0].artist}")

    def _add_selected_artist_to_queue(self) -> None:
        self._enqueue_collection_to_queue(
            self._selected_artist_tracks(), collection_type="artist", play_next=False
        )

    def _play_selected_artist_next(self) -> None:
        self._enqueue_collection_to_queue(
            self._selected_artist_tracks(), collection_type="artist", play_next=True
        )

    def _enqueue_collection_to_queue(
        self,
        tracks: list[TrackListItem],
        *,
        collection_type: str,
        play_next: bool,
    ) -> None:
        """Queue a complete album or artist collection in its precomputed order."""

        if not tracks:
            return
        had_current_track = self.playback_controller.current_track is not None
        added = self.playback_controller.enqueue_tracks(tracks, play_next=play_next)
        collection_name = tracks[0].album if collection_type == "album" else tracks[0].artist
        if play_next and had_current_track:
            message = f"Queued {added:,} track(s) from {collection_name} to play next."
        elif play_next:
            message = (
                f"Started playback with {added:,} track(s) from {collection_name} "
                "because the queue was empty."
            )
        else:
            message = (
                f"Added {added:,} track(s) from {collection_name} "
                "to the end of the playback queue."
            )
        self.status_label.setText(message)

    def _add_selected_artist_to_playlist(self) -> None:
        playlist_id = self._selected_manual_playlist_id()
        tracks = self._selected_artist_tracks()
        if playlist_id is None or not tracks:
            self._update_artist_action_state()
            return
        try:
            added = self.playlist_service.add_tracks(
                playlist_id, [track.id for track in tracks]
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Could not update playlist", str(exc))
            return
        self._refresh_playlists()
        self.status_label.setText(
            f"Added {added:,} track(s) by {tracks[0].artist} to the selected playlist."
            if added
            else f"All tracks by {tracks[0].artist} are already in the selected playlist."
        )


    def _browse_artist_row(self, row: int, _column: int) -> None:
        item = self.artists_table.item(row, 0)
        if item is None:
            return
        artist_key = item.data(Qt.ItemDataRole.UserRole)
        if not artist_key:
            return
        self._browse_filter = ("artist", str(artist_key))
        self.browse_tabs.setCurrentIndex(self._tracks_tab_index)
        self._apply_track_filters()

    def _browse_album_row(self, row: int, _column: int) -> None:
        item = self.albums_table.item(row, 0)
        if item is None:
            return
        album_key = item.data(Qt.ItemDataRole.UserRole)
        if not album_key or len(album_key) != 2:
            return
        self._browse_filter = ("album", str(album_key[0]), str(album_key[1]))
        self.browse_tabs.setCurrentIndex(self._tracks_tab_index)
        self._apply_track_filters()

    def _clear_browse_filter(self) -> None:
        if self._browse_filter is None:
            return
        self._browse_filter = None
        self._apply_track_filters()

    def _visible_tracks(self) -> list[TrackListItem]:
        """Return tracks in the current visual table order, respecting user sorting."""
        visible: list[TrackListItem] = []
        for row in range(self.tracks_table.rowCount()):
            item = self.tracks_table.item(row, 0)
            if item is None:
                continue
            track_id = item.data(Qt.ItemDataRole.UserRole)
            track = self._tracks_by_id.get(int(track_id)) if track_id is not None else None
            if track is not None:
                visible.append(track)
        return visible

    def _selected_track_ids(self) -> list[int]:
        rows = sorted({index.row() for index in self.tracks_table.selectionModel().selectedRows()})
        selected: list[int] = []
        for row in rows:
            item = self.tracks_table.item(row, 0)
            if item is not None:
                track_id = item.data(Qt.ItemDataRole.UserRole)
                if track_id is not None:
                    selected.append(int(track_id))
        return selected

    def _selected_tracks_for_queue(self) -> list[TrackListItem]:
        """Resolve selected visible rows in their current table order."""

        return [
            self._tracks_by_id[track_id]
            for track_id in self._selected_track_ids()
            if track_id in self._tracks_by_id
        ]

    def _update_queue_action_state(self, *_args) -> None:
        has_selection = bool(self._selected_tracks_for_queue())
        self.add_to_queue_button.setEnabled(has_selection)
        self.play_next_button.setEnabled(has_selection)

    def _add_selected_to_queue(self) -> None:
        tracks = self._selected_tracks_for_queue()
        if not tracks:
            self._update_queue_action_state()
            return
        added = self.playback_controller.enqueue_tracks(tracks)
        self.status_label.setText(
            f"Added {added:,} track(s) to the end of the playback queue."
        )

    def _play_selected_next(self) -> None:
        tracks = self._selected_tracks_for_queue()
        if not tracks:
            self._update_queue_action_state()
            return
        had_current_track = self.playback_controller.current_track is not None
        added = self.playback_controller.enqueue_tracks(tracks, play_next=True)
        self.status_label.setText(
            f"Queued {added:,} track(s) to play next."
            if had_current_track
            else f"Started playback with {added:,} track(s) because the queue was empty."
        )

    def _play_selected(self) -> None:
        selected_ids = self._selected_track_ids()
        if not selected_ids:
            self.status_label.setText("Select a track first, or double-click a song to play it.")
            return
        self._play_queue_from_track(selected_ids[0])

    def _play_row(self, row: int, _column: int) -> None:
        item = self.tracks_table.item(row, 0)
        if item is None:
            return
        track_id = item.data(Qt.ItemDataRole.UserRole)
        if track_id is not None:
            self._play_queue_from_track(int(track_id))

    def _play_queue_from_track(self, track_id: int) -> None:
        tracks = self._visible_tracks()
        start_index = next((index for index, track in enumerate(tracks) if track.id == track_id), None)
        if start_index is None:
            self.status_label.setText("That track is no longer in the visible library.")
            return
        self.playback_controller.play_queue(tracks, start_index)
        self.status_label.setText(f"Playing: {tracks[start_index].title}")

    def _selected_playlist_ref(self) -> tuple[str, int] | None:
        """Return the selected playlist kind and ID without conflating manual and smart IDs."""

        value = self.playlist_combo.currentData()
        if isinstance(value, int) and not isinstance(value, bool):
            return ("manual", value)
        if (
            isinstance(value, (tuple, list))
            and len(value) == 2
            and value[0] in {"manual", "smart"}
            and isinstance(value[1], int)
            and not isinstance(value[1], bool)
        ):
            return (str(value[0]), value[1])
        return None

    def _selected_manual_playlist_id(self) -> int | None:
        selected = self._selected_playlist_ref()
        return selected[1] if selected is not None and selected[0] == "manual" else None

    def _selected_smart_playlist_id(self) -> int | None:
        selected = self._selected_playlist_ref()
        return selected[1] if selected is not None and selected[0] == "smart" else None

    def _on_playlist_selection_changed(self, *_args) -> None:
        self._update_album_action_state()
        self._update_artist_action_state()
        self._refresh_playlist_tracks()

    def _refresh_playlist_tracks(self) -> None:
        selected = self._selected_playlist_ref()
        self._playlist_tracks = []
        self._playlist_total_count = 0
        self._playlist_preview_truncated = False
        description_text = "Select a playlist to view its description."
        description_tooltip = description_text
        preview_error = None

        if selected is not None and selected[0] == "manual":
            playlist_id = selected[1]
            self._playlist_tracks = self.playlist_service.list_tracks(playlist_id)
            self._playlist_total_count = len(self._playlist_tracks)
            selected_playlist = next(
                (item for item in self._playlist_summaries if item.id == playlist_id),
                None,
            )
            if selected_playlist is not None and selected_playlist.description:
                description_text = selected_playlist.description
            else:
                description_text = "No description yet. Choose Edit Description to add one."
            description_tooltip = description_text
            self.playlist_tracks_hint_label.setText(
                "Select a playlist above. Double click a track to play from that position, "
                "or use Move Up and Move Down to change its order."
            )

        elif selected is not None and selected[0] == "smart":
            smart_id = selected[1]
            summary = next(
                (item for item in self._smart_playlist_summaries if item.id == smart_id),
                None,
            )
            try:
                preview = self.smart_playlist_service.preview_smart_playlist(
                    smart_id,
                    limit=500,
                )
                self._playlist_tracks = list(preview.tracks)
                self._playlist_total_count = preview.total_count
                self._playlist_preview_truncated = preview.truncated
            except (RuntimeError, ValueError) as exc:
                preview_error = str(exc)
                logger.warning("Could not refresh smart playlist %s: %s", smart_id, exc)

            if summary is not None:
                logic = "all rules must match (AND)" if summary.match_all else "any rule may match (OR)"
                description_text = summary.description or (
                    f"Smart playlist · {logic} · {len(summary.rules)} rule(s)"
                )
                rule_lines = []
                for rule in summary.rules:
                    value = (
                        f"{rule.value[0]} to {rule.value[1]}"
                        if isinstance(rule.value, tuple)
                        else "is set"
                        if rule.value is None
                        else str(rule.value)
                    )
                    rule_lines.append(f"{rule.field} {rule.operator} {value}")
                description_tooltip = (
                    f"{description_text}\n\nSmart playlist · {logic}\n"
                    + "\n".join(rule_lines)
                )
            else:
                description_text = "This smart playlist is no longer available."
                description_tooltip = description_text

            self.playlist_tracks_hint_label.setText(
                "Smart playlist results search all indexed music folders, are read only and recalculate from current library metadata. "
                + (
                    f"Showing the first 500 of {self._playlist_total_count:,} matches. "
                    if self._playlist_preview_truncated
                    else ""
                )
                + "Double click a track to play from that position."
            )

        else:
            self.playlist_tracks_hint_label.setText(
                "Select a manual or smart playlist above to browse its tracks."
            )

        if preview_error:
            description_text += f"\n\nUnable to refresh smart playlist: {preview_error}"
            description_tooltip = description_text

        self.playlist_description_label.setText(description_text)
        self.playlist_description_label.setToolTip(description_tooltip)
        self.playlist_tracks_table.setSortingEnabled(False)
        self.playlist_tracks_table.clearSelection()
        self.playlist_tracks_table.setRowCount(len(self._playlist_tracks))
        for row, track in enumerate(self._playlist_tracks):
            order_item = QTableWidgetItem(str(row + 1))
            order_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            title_item = QTableWidgetItem(track.title)
            title_item.setData(Qt.ItemDataRole.UserRole, track.id)
            title_item.setToolTip(track.path)
            cells = (
                order_item,
                title_item,
                QTableWidgetItem(track.artist),
                QTableWidgetItem(track.album),
            )
            for column, item in enumerate(cells):
                self.playlist_tracks_table.setItem(row, column, item)

        self.playlist_tracks_empty_label.setVisible(not self._playlist_tracks)
        if selected is None:
            empty_text = "Create or select a playlist to browse its tracks."
        elif selected[0] == "smart":
            empty_text = (
                "No tracks currently match this smart playlist."
                if not preview_error
                else "This smart playlist could not be evaluated. Review its saved rules."
            )
        else:
            empty_text = (
                "This playlist is empty. Add tracks from the Tracks, Albums or Artists tabs."
            )
        self.playlist_tracks_empty_label.setText(empty_text)

        tab_label = (
            f"Smart ({self._playlist_total_count:,})"
            if selected is not None and selected[0] == "smart"
            else f"Playlist ({self._playlist_total_count:,})"
        )
        self.browse_tabs.setTabText(self._playlist_tab_index, tab_label)
        self._update_playlist_action_state()


    def _selected_playlist_rows(self) -> list[int]:
        return sorted(
            {index.row() for index in self.playlist_tracks_table.selectionModel().selectedRows()}
        )

    def _selected_playlist_track_ids(self) -> list[int]:
        selected: list[int] = []
        for row in self._selected_playlist_rows():
            item = self.playlist_tracks_table.item(row, 1)
            if item is not None:
                track_id = item.data(Qt.ItemDataRole.UserRole)
                if track_id is not None:
                    selected.append(int(track_id))
        return selected

    def _update_playlist_action_state(self, *_args) -> None:
        selected = self._selected_playlist_ref()
        has_playlist = selected is not None
        is_manual = has_playlist and selected[0] == "manual"
        selected_rows = self._selected_playlist_rows()
        single_row = selected_rows[0] if len(selected_rows) == 1 else None

        self.play_playlist_button.setEnabled(has_playlist and self._playlist_total_count > 0)
        self.add_to_playlist_button.setEnabled(bool(is_manual))
        self.export_playlist_button.setEnabled(bool(is_manual))
        self.backup_playlists_button.setEnabled(bool(self._playlist_summaries))
        self.delete_playlist_button.setEnabled(bool(is_manual))
        self.rename_playlist_button.setEnabled(bool(is_manual))
        self.edit_playlist_description_button.setEnabled(bool(is_manual))
        self.remove_from_playlist_button.setEnabled(bool(is_manual and selected_rows))
        self.move_playlist_track_up_button.setEnabled(
            bool(is_manual and single_row is not None and single_row > 0)
        )
        self.move_playlist_track_down_button.setEnabled(
            bool(
                is_manual
                and single_row is not None
                and single_row < len(self._playlist_tracks) - 1
            )
        )

    def _refresh_playlists(self) -> None:
        current_ref = (
            self.playlist_combo.currentData()
            if hasattr(self, "playlist_combo")
            else None
        )
        self._playlist_summaries = self.playlist_service.list_playlists()
        self._smart_playlist_summaries = self.smart_playlist_service.list_smart_playlists()

        self.playlist_combo.blockSignals(True)
        self.playlist_combo.clear()
        self.playlist_combo.addItem("Select a playlist…", None)

        for playlist in self._playlist_summaries:
            self.playlist_combo.addItem(
                f"{playlist.name}  ({playlist.track_count})",
                playlist.id,
            )
            self.playlist_combo.setItemData(
                self.playlist_combo.count() - 1,
                playlist.description or "No description",
                Qt.ItemDataRole.ToolTipRole,
            )

        if self._smart_playlist_summaries:
            self.playlist_combo.insertSeparator(self.playlist_combo.count())
            for summary in self._smart_playlist_summaries:
                try:
                    count = self.smart_playlist_service.preview_smart_playlist(
                        summary.id,
                        limit=1,
                    ).total_count
                    count_text = f"{count:,}"
                    tooltip = summary.description or "Smart playlist · live matching results"
                except (RuntimeError, ValueError) as exc:
                    count_text = "?"
                    tooltip = f"Could not evaluate saved rules: {exc}"
                    logger.warning("Could not count smart playlist %s: %s", summary.id, exc)

                self.playlist_combo.addItem(
                    f"[Smart] {summary.name}  ({count_text})",
                    ("smart", summary.id),
                )
                self.playlist_combo.setItemData(
                    self.playlist_combo.count() - 1,
                    tooltip,
                    Qt.ItemDataRole.ToolTipRole,
                )

        selected_index = next(
            (
                index
                for index in range(self.playlist_combo.count())
                if self.playlist_combo.itemData(index) == current_ref
            ),
            0,
        )
        self.playlist_combo.setCurrentIndex(selected_index)
        self.playlist_combo.blockSignals(False)
        self._on_playlist_selection_changed()


    def _manage_smart_playlists(self) -> None:
        dialog = SmartPlaylistDialog(
            self.smart_playlist_service,
            self.playback_controller,
            self,
        )
        dialog.exec()
        self._refresh_playlists()

    def _create_playlist(self) -> None:
        name, accepted = QInputDialog.getText(self, "Create playlist", "Playlist name:")
        if not accepted:
            return
        try:
            playlist_id = self.playlist_service.create_playlist(name)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not create playlist", str(exc))
            return
        self._refresh_playlists()
        index = self.playlist_combo.findData(playlist_id)
        if index >= 0:
            self.playlist_combo.setCurrentIndex(index)
        self.status_label.setText("Playlist created. Select songs and choose Add Selected.")

    def _rename_selected_playlist(self) -> None:
        playlist_id = self._selected_manual_playlist_id()
        if playlist_id is None:
            return
        playlist_name = self.playlist_combo.currentText().rsplit("  (", 1)[0]
        name, accepted = QInputDialog.getText(
            self,
            "Rename playlist",
            "Playlist name:",
            QLineEdit.EchoMode.Normal,
            playlist_name,
        )
        if not accepted:
            return
        try:
            renamed = self.playlist_service.rename_playlist(playlist_id, name)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not rename playlist", str(exc))
            return
        if not renamed:
            QMessageBox.warning(
                self,
                "Could not rename playlist",
                "The selected playlist no longer exists.",
            )
            self._refresh_playlists()
            return
        cleaned_name = " ".join(name.split()).strip()
        self._refresh_playlists()
        self.status_label.setText(f'Playlist "{cleaned_name}" renamed.')


    def _edit_selected_playlist_description(self) -> None:
        playlist_id = self._selected_manual_playlist_id()
        if playlist_id is None:
            return
        selected_playlist = next(
            (playlist for playlist in self._playlist_summaries if playlist.id == playlist_id),
            None,
        )
        if selected_playlist is None:
            self._refresh_playlists()
            return

        description, accepted = QInputDialog.getMultiLineText(
            self,
            "Edit playlist description",
            "Description:",
            selected_playlist.description or "",
        )
        if not accepted:
            return
        try:
            updated = self.playlist_service.update_playlist_description(
                playlist_id, description
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Could not update playlist description", str(exc))
            return
        if not updated:
            QMessageBox.warning(
                self,
                "Could not update playlist description",
                "The selected playlist no longer exists.",
            )
            self._refresh_playlists()
            return

        self._refresh_playlists()
        self.status_label.setText(
            "Playlist description updated."
            if description.strip()
            else "Playlist description cleared."
        )


    def _import_playlist_file(self) -> None:
        source_path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Import playlist",
            str(Path.home()),
            "M3U playlists (*.m3u *.m3u8)",
        )
        if not source_path:
            return

        try:
            parsed = read_playlist_file(Path(source_path))
            if not parsed.entries:
                detail = (
                    f" The file contained {len(parsed.skipped_entries)} unsupported or remote "
                    "entry/entries."
                    if parsed.skipped_entries
                    else ""
                )
                raise ValueError("No local playlist entries could be imported." + detail)
            playlist_name = Path(source_path).stem.strip() or "Imported Playlist"
            summary = self.playlist_service.create_playlist_from_paths(
                playlist_name,
                [entry.path for entry in parsed.entries],
            )
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not import playlist", str(exc))
            return

        self._refresh_playlists()
        selected_index = self.playlist_combo.findData(summary.playlist_id)
        if selected_index >= 0:
            self.playlist_combo.setCurrentIndex(selected_index)

        skipped_count = (
            summary.duplicate_count
            + len(summary.missing_paths)
            + len(summary.unavailable_paths)
            + len(parsed.skipped_entries)
        )
        message = (
            f'Imported "{summary.playlist_name}". Added {summary.added_count:,} track(s); '
            f"skipped {skipped_count:,} entry/entries."
        )
        details = []
        if summary.duplicate_count:
            details.append(f"Duplicate entries: {summary.duplicate_count:,}")
        if summary.missing_paths:
            details.append(f"Not found in library: {len(summary.missing_paths):,}")
        if summary.unavailable_paths:
            details.append(f"Unavailable in library: {len(summary.unavailable_paths):,}")
        if parsed.skipped_entries:
            details.append(f"Non-local entries skipped: {len(parsed.skipped_entries):,}")
        if details:
            message += "\n\n" + "\n".join(details)
        self.status_label.setText(message.split("\n", maxsplit=1)[0])
        QMessageBox.information(self, "Playlist imported", message)

    def _export_selected_playlist(self) -> None:
        playlist_id = self._selected_manual_playlist_id()
        if playlist_id is None:
            return
        playlist_name = self.playlist_combo.currentText().rsplit("  (", 1)[0]
        destination, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export playlist",
            str(Path.home() / f"{playlist_name}.m3u8"),
            "M3U8 playlist (*.m3u8);;M3U playlist (*.m3u)",
        )
        if not destination:
            return

        target = Path(destination)
        if not target.suffix:
            extension = ".m3u" if selected_filter.startswith("M3U playlist") else ".m3u8"
            target = target.with_suffix(extension)
        try:
            tracks = self.playlist_service.list_export_tracks(playlist_id)
            exported_count = write_playlist_file(target, tracks)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not export playlist", str(exc))
            return

        unavailable_count = sum(not track.is_available for track in tracks)
        self.status_label.setText(
            f'Exported "{playlist_name}" with {exported_count:,} track path(s).'
        )
        detail = (
            f"\n{unavailable_count:,} unavailable file path(s) were retained in the export."
            if unavailable_count
            else ""
        )
        QMessageBox.information(
            self,
            "Playlist exported",
            f'Exported "{playlist_name}" with {exported_count:,} track path(s) to:\n{target}{detail}',
        )


    def _back_up_playlists(self) -> None:
        playlists = self.playlist_service.create_backup_snapshot()
        if not playlists:
            QMessageBox.information(
                self,
                "No playlists to back up",
                "Create a playlist before making a playlist backup.",
            )
            return

        destination, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Back up playlists",
            str(Path.home() / "MeloReel-Playlists.melo.json"),
            "MeloReel playlist backup (*.melo.json);;JSON files (*.json)",
        )
        if not destination:
            return

        target = Path(destination)
        if target.suffix.casefold() != ".json":
            target = target.with_suffix(".melo.json")
        try:
            summary = write_playlist_backup(target, playlists)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not back up playlists", str(exc))
            return

        unavailable_count = sum(
            not track.is_available
            for playlist in playlists
            for track in playlist.tracks
        )
        self.status_label.setText(
            f"Backed up {summary.playlist_count:,} playlist(s) and "
            f"{summary.track_count:,} track path(s)."
        )
        detail = (
            f"\nThe backup also retains {unavailable_count:,} unavailable track path(s)."
            if unavailable_count
            else ""
        )
        QMessageBox.information(
            self,
            "Playlist backup complete",
            f"Backed up {summary.playlist_count:,} playlist(s) and "
            f"{summary.track_count:,} track path(s) to:\n{target}{detail}",
        )

    def _restore_playlists(self) -> None:
        source, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Restore playlists",
            str(Path.home()),
            "MeloReel playlist backup (*.melo.json);;JSON files (*.json)",
        )
        if not source:
            return

        try:
            backup = read_playlist_backup(Path(source))
            summary = self.playlist_service.restore_backup(backup.playlists)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not restore playlists", str(exc))
            return

        self._refresh_playlists()
        if summary.playlist_ids:
            selected_index = self.playlist_combo.findData(summary.playlist_ids[0])
            if selected_index >= 0:
                self.playlist_combo.setCurrentIndex(selected_index)

        message = (
            f"Restored {summary.playlist_count:,} playlist(s) and matched "
            f"{summary.restored_track_count:,} track path(s)."
        )
        details: list[str] = []
        if summary.renamed_playlist_count:
            details.append(
                f"Name conflicts: {summary.renamed_playlist_count:,} playlist(s) "
                "were restored with a (Restored) suffix."
            )
        if summary.missing_paths:
            details.append(
                f"Not in this library: {len(summary.missing_paths):,} track path(s) "
                "remain listed in the backup file but could not be linked."
            )
        if summary.unavailable_count:
            details.append(
                f"Unavailable in this library: {summary.unavailable_count:,} "
                "known track(s) were retained in the restored playlists."
            )
        if summary.duplicate_count:
            details.append(
                f"Repeated paths skipped: {summary.duplicate_count:,}."
            )
        if details:
            message += "\n\n" + "\n".join(details)

        self.status_label.setText(message.split("\n", maxsplit=1)[0])
        QMessageBox.information(self, "Playlist restore complete", message)

    def _add_selected_to_playlist(self) -> None:
        playlist_id = self._selected_manual_playlist_id()
        selected_ids = self._selected_track_ids()
        if playlist_id is None:
            QMessageBox.information(
                self,
                "Choose a manual playlist",
                "Select a manual playlist. Smart playlists are read only.",
            )
            return
        if not selected_ids:
            QMessageBox.information(self, "Select tracks", "Select one or more songs to add.")
            return
        try:
            added = self.playlist_service.add_tracks(playlist_id, selected_ids)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not update playlist", str(exc))
            return
        self._refresh_playlists()
        self.status_label.setText(f"Added {added} track(s) to the selected playlist.")


    def _remove_selected_from_playlist(self) -> None:
        playlist_id = self._selected_manual_playlist_id()
        selected_ids = self._selected_playlist_track_ids()
        if playlist_id is None or not selected_ids:
            return
        removed = sum(
            self.playlist_service.remove_track(playlist_id, track_id)
            for track_id in selected_ids
        )
        self._refresh_playlists()
        self.status_label.setText(f"Removed {removed:,} track(s) from the selected playlist.")


    def _move_selected_playlist_track(self, offset: int) -> None:
        playlist_id = self._selected_manual_playlist_id()
        selected_ids = self._selected_playlist_track_ids()
        if playlist_id is None or len(selected_ids) != 1:
            self._update_playlist_action_state()
            return
        track_id = selected_ids[0]
        moved = self.playlist_service.move_track(playlist_id, track_id, offset)
        if not moved:
            self._update_playlist_action_state()
            return
        self._refresh_playlist_tracks()
        row = next(
            (index for index, track in enumerate(self._playlist_tracks) if track.id == track_id),
            None,
        )
        if row is not None:
            self.playlist_tracks_table.selectRow(row)
        self.status_label.setText("Playlist order updated.")


    def _delete_selected_playlist(self) -> None:
        playlist_id = self._selected_manual_playlist_id()
        if playlist_id is None:
            QMessageBox.information(
                self,
                "Choose a manual playlist",
                "Select a manual playlist to delete.",
            )
            return
        playlist_name = self.playlist_combo.currentText().split("  (")[0]
        confirmation = QMessageBox.question(
            self,
            "Delete playlist",
            f'Delete "{playlist_name}"? Your audio files will not be affected.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return
        self.playlist_service.delete_playlist(playlist_id)
        self._refresh_playlists()
        self.status_label.setText(f'Playlist "{playlist_name}" deleted.')


    def _play_selected_playlist(self) -> None:
        selected = self._selected_playlist_ref()
        if selected is None:
            QMessageBox.information(
                self,
                "Choose a playlist",
                "Select a manual or smart playlist to play.",
            )
            return

        if selected[0] == "smart":
            try:
                preview = self.smart_playlist_service.preview_smart_playlist(
                    selected[1],
                    limit=None,
                )
            except (RuntimeError, ValueError) as exc:
                QMessageBox.warning(self, "Could not play smart playlist", str(exc))
                return
            tracks = list(preview.tracks)
            if not tracks:
                self.status_label.setText("No tracks currently match this smart playlist.")
                self._refresh_playlists()
                return
            self.playback_controller.play_queue(tracks, 0, preserve_order=True)
            self.status_label.setText(
                f"Playing all {len(tracks):,} matches from {self.playlist_combo.currentText()}."
            )
            return

        tracks = list(self._playlist_tracks)
        if not tracks:
            self.status_label.setText("This playlist has no available tracks yet.")
            return
        self.playback_controller.play_queue(tracks, 0)
        self.status_label.setText(f"Playing playlist: {self.playlist_combo.currentText()}")

    def _play_selected_playlist_row(self, row: int, _column: int) -> None:
        if not 0 <= row < len(self._playlist_tracks):
            return
        selected = self._selected_playlist_ref()
        if selected is not None and selected[0] == "smart":
            track_id = self._playlist_tracks[row].id
            try:
                preview = self.smart_playlist_service.preview_smart_playlist(
                    selected[1],
                    limit=None,
                )
            except (RuntimeError, ValueError) as exc:
                QMessageBox.warning(self, "Could not play smart playlist", str(exc))
                return
            tracks = list(preview.tracks)
            start_index = next(
                (index for index, track in enumerate(tracks) if track.id == track_id),
                None,
            )
            if start_index is None:
                self._refresh_playlist_tracks()
                self.status_label.setText("That track no longer matches this smart playlist.")
                return
            self.playback_controller.play_queue(
                tracks,
                start_index,
                preserve_order=True,
            )
        else:
            self.playback_controller.play_queue(self._playlist_tracks, row)
        self.status_label.setText(
            f"Playing from playlist: {self._playlist_tracks[row].title}"
        )



    def _relocate_selected_location(self) -> None:
        """Remap a moved library root without changing its source media."""
        location_id = self.location_combo.currentData()
        active_workers = (
            self._active_worker,
            self._active_audit_worker,
            self._active_model_worker,
            self._active_genre_worker,
        )
        if location_id is None or any(worker is not None for worker in active_workers):
            return

        current_path = Path(self.location_combo.currentText())
        initial_directory = str(current_path.parent if current_path.parent.is_dir() else Path.home())
        title = "Select the relocated Music Folder"
        directory = QFileDialog.getExistingDirectory(self, title, initial_directory)
        if not directory:
            return

        answer = QMessageBox.question(
            self,
            "Relocate library folder",
            "This updates the registered folder and remaps indexed media using its relative path. "
            "Keep the folder's internal structure unchanged. Media files will not be moved, "
            "renamed, or modified. Files not found at their expected paths remain in the "
            "catalogue as unavailable.\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            result = self.service.relocate_location(int(location_id), Path(directory))
        except ValueError as exc:
            QMessageBox.warning(self, "Could not relocate library folder", str(exc))
            return

        self._refresh_locations(preferred_id=int(location_id))
        self._refresh_library_views()
        summary = (
            f"Updated folder path. {result.files_found:,} of {result.records_updated:,} "
            f"indexed track(s) found; {result.files_missing:,} remain unavailable."
        )
        if result.files_size_changed:
            summary += (
                f" {result.files_size_changed:,} file(s) changed size and should be refreshed "
                "with Scan Selected."
            )
        self.status_label.setText(summary)
        QMessageBox.information(
            self,
            "Library folder relocated",
            summary + "\n\nUse Scan Selected to discover new media and refresh changed metadata.",
        )

    def _choose_music_folder(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Select a Music Folder", str(Path.home()))
        if not directory:
            return
        try:
            location_id = self.service.add_location(Path(directory))
        except ValueError as exc:
            QMessageBox.warning(self, "Could not add music folder", str(exc))
            return
        self._refresh_locations(preferred_id=location_id)
        self._scan_selected_location()

    def _audit_library(self) -> None:
        if any(
            worker is not None
            for worker in (
                self._active_worker,
                self._active_audit_worker,
                self._active_model_worker,
                self._active_genre_worker,
            )
        ):
            return

        self._active_audit_worker = LibraryAuditWorker(self.service.database)
        self._active_audit_worker.signals.progress.connect(
            self._on_library_audit_progress
        )
        self._active_audit_worker.signals.finished.connect(
            self._on_library_audit_finished
        )
        self._active_audit_worker.signals.failed.connect(
            self._on_library_audit_failed
        )
        self._set_scan_controls_enabled(False)
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setFormat("Auditing music library without changing files…")
        self.scan_progress.show()
        self.status_label.setText(
            "Checking metadata, local artwork, file availability and exact duplicate content…"
        )
        self.thread_pool.start(self._active_audit_worker)

    def _on_library_audit_progress(self, progress) -> None:
        self.scan_progress.setRange(0, max(progress.total, 1))
        self.scan_progress.setValue(progress.completed)
        self.scan_progress.setFormat(
            f"Auditing library {progress.completed:,} of {progress.total:,}"
        )
        self.status_label.setText(f"Checking: {Path(progress.path).name}")

    def _on_library_audit_finished(self, report) -> None:
        self._active_audit_worker = None
        self._set_scan_controls_enabled(True)
        self.scan_progress.hide()
        self.status_label.setText(
            f"Library audit complete: {report.total_tracks:,} tracks inspected, "
            f"{report.duplicate_file_count:,} exact duplicate files and "
            f"{report.issue_count:,} findings."
        )
        dialog = LibraryAuditDialog(report, self)
        dialog.exec()

    def _on_library_audit_failed(self, message: str) -> None:
        self._active_audit_worker = None
        self._set_scan_controls_enabled(True)
        self.scan_progress.hide()
        self.status_label.setText("The music library audit could not be completed.")
        QMessageBox.warning(self, "Music library audit failed", message)
        logger.error("Music library audit failed: %s", message)

    def _scan_selected_location(self) -> None:
        location_id = self.location_combo.currentData()
        if (
            location_id is None
            or self._active_worker is not None
            or self._active_audit_worker is not None
            or self._active_model_worker is not None
            or self._active_genre_worker is not None
        ):
            return

        self._active_worker = ScanWorker(self.service, int(location_id))
        self._active_worker.signals.progress.connect(self._on_scan_progress)
        self._active_worker.signals.finished.connect(self._on_scan_finished)
        self._active_worker.signals.failed.connect(self._on_scan_failed)
        self.scan_button.setEnabled(False)
        self.audit_button.setEnabled(False)
        self.add_folder_button.setEnabled(False)
        self.refresh_button.setEnabled(False)
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setFormat("Scanning music library…")
        self.scan_progress.show()
        self.status_label.setText("Discovering audio files and reading metadata…")
        self.status_message.emit("Music scan started.")
        self.thread_pool.start(self._active_worker)

    def _on_scan_progress(self, progress: ScanProgress) -> None:
        self.scan_progress.setRange(0, max(progress.total, 1))
        self.scan_progress.setValue(progress.current)
        self.scan_progress.setFormat(f"Scanning {progress.current:,} of {progress.total:,}")

    def _on_scan_finished(self, result: ScanResult) -> None:
        self._active_worker = None
        self._set_scan_controls_enabled(True)
        self.scan_progress.hide()
        self._refresh_tracks()
        self._refresh_playlists()
        summary = (
            f"Music scan complete: {result.files_added:,} added, "
            f"{result.files_updated:,} updated, {result.files_unchanged:,} unchanged, "
            f"{result.files_failed:,} failed."
        )
        self.status_label.setText(summary)
        self.status_message.emit(summary)
        if result.errors:
            logger.warning("Music scan completed with %s issue(s).", len(result.errors))
            QMessageBox.warning(
                self,
                "Music scan completed with warnings",
                "Some files could not be indexed. The rest of your library was still scanned.\n\n"
                + "\n".join(result.errors[:8]),
            )

    def _on_scan_failed(self, message: str) -> None:
        self._active_worker = None
        self._set_scan_controls_enabled(True)
        self.scan_progress.hide()
        self.status_label.setText("The music scan could not be completed.")
        self.status_message.emit("Music scan failed.")
        QMessageBox.critical(self, "Music scan failed", message)
        logger.error("Music library scan failed: %s", message)

    def shutdown(self) -> None:
        """Persist browse context and wait for work before the database closes."""
        self._browse_state_save_timer.stop()
        self._save_browse_state()
        self.thread_pool.waitForDone()
        self._active_worker = None
        self._active_audit_worker = None

    def _set_scan_controls_enabled(self, enabled: bool) -> None:
        self.scan_button.setEnabled(enabled and self.location_combo.count() > 0)
        self.audit_button.setEnabled(enabled)
        self.add_folder_button.setEnabled(enabled)
        self.refresh_button.setEnabled(enabled)
        self.relocate_folder_button.setEnabled(
            enabled and self.location_combo.currentData() is not None
        )
        self._refresh_genre_ai_controls()


def _format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _format_format(mime_type: str | None, path: str, codec: str | None = None) -> str:
    # Prefer detected container metadata when the filename extension is misleading.
    if mime_type and mime_type.casefold() == "audio/mp4":
        return f"{codec} / MP4" if codec else "MP4"
    extension = Path(path).suffix.removeprefix(".").upper()
    if extension:
        return extension
    if mime_type:
        return mime_type.replace("audio/", "").upper().split(";", maxsplit=1)[0]
    return "—"
