"""Home dashboard with collection totals and recent media activity."""

from __future__ import annotations

from datetime import UTC, datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from meloreel.ui.theme import apply_workspace_theme
from meloreel.dashboard.service import HomeDashboardData, HomeDashboardService
from meloreel.database.connection import Database


class HomeDashboardPage(QWidget):
    """Home dashboard for the user's local media collection."""

    navigate_requested = Signal(str)
    resume_movie_requested = Signal(int)
    play_recent_track_requested = Signal(int)
    open_recent_movie_requested = Signal(int)

    def __init__(self, database: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("homeDashboardPage")
        self.service = HomeDashboardService(database)
        self.metric_values: dict[str, QLabel] = {}
        self._build_interface()
        self._apply_styles()
        self.refresh()

    def _build_interface(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(self)
        scroll.setObjectName("homeDashboardScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(38, 30, 38, 28)
        layout.setSpacing(15)

        header = QHBoxLayout()
        heading = QVBoxLayout()
        eyebrow = QLabel("MELOREEL  /  YOUR SPACE")
        eyebrow.setObjectName("homeEyebrow")
        title = QLabel("Welcome home")
        title.setObjectName("homeTitle")
        subtitle = QLabel("Your collection at a glance, with the latest additions and listening activity.")
        subtitle.setObjectName("homeSubtitle")
        subtitle.setWordWrap(True)
        heading.addWidget(eyebrow)
        heading.addWidget(title)
        heading.addWidget(subtitle)
        header.addLayout(heading, 1)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setObjectName("refreshDashboardButton")
        self.refresh_button.clicked.connect(lambda checked=False: self.refresh())
        header.addWidget(self.refresh_button, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(header)

        quick_actions = QHBoxLayout()
        quick_actions.setSpacing(8)
        self.open_music_button = QPushButton("Open Music")
        self.open_music_button.setObjectName("homeOpenMusicButton")
        self.open_music_button.clicked.connect(lambda checked=False: self.navigate_requested.emit("Music"))
        self.open_cinema_button = QPushButton("Open Cinema")
        self.open_cinema_button.setObjectName("homeOpenCinemaButton")
        self.open_cinema_button.clicked.connect(lambda checked=False: self.navigate_requested.emit("Cinema"))
        self.open_analytics_button = QPushButton("Listening Analytics")
        self.open_analytics_button.setObjectName("homeOpenAnalyticsButton")
        self.open_analytics_button.clicked.connect(lambda checked=False: self.navigate_requested.emit("Analytics"))
        quick_actions.addWidget(self.open_music_button)
        quick_actions.addWidget(self.open_cinema_button)
        quick_actions.addWidget(self.open_analytics_button)
        quick_actions.addStretch(1)
        layout.addLayout(quick_actions)

        self.continue_watching_table, self.continue_watching_empty = self._create_table(
            "homeContinueWatchingTable",
            ["MOVIE", "PROGRESS", "REMAINING", "LAST PLAYED"],
        )
        self.continue_watching_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.continue_watching_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.continue_watching_table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.continue_watching_table.itemDoubleClicked.connect(
            lambda _item: self._resume_selected_movie()
        )
        self.continue_watching_table.itemSelectionChanged.connect(
            self._update_resume_button
        )
        self.resume_movie_button = QPushButton("Resume selected")
        self.resume_movie_button.setObjectName("homeResumeMovieButton")
        self.resume_movie_button.setEnabled(False)
        self.resume_movie_button.clicked.connect(
            lambda checked=False: self._resume_selected_movie()
        )
        layout.addWidget(
            self._section_panel(
                "CONTINUE WATCHING",
                self.continue_watching_table,
                self.continue_watching_empty,
                action_button=self.resume_movie_button,
            )
        )

        metrics = QHBoxLayout()
        metrics.setSpacing(9)
        for key, label in (
            ("tracks", "AVAILABLE TRACKS"),
            ("artists", "ARTISTS"),
            ("albums", "ALBUMS"),
            ("movies", "AVAILABLE MOVIES"),
            ("playlists", "PLAYLISTS"),
        ):
            card = QFrame()
            card.setObjectName("homeMetricCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(13, 13, 13, 13)
            card_layout.setSpacing(6)
            caption = QLabel(label)
            caption.setObjectName("homeMetricCaption")
            value = QLabel("0")
            value.setObjectName("homeMetricValue")
            value.setMinimumHeight(30)
            self.metric_values[key] = value
            card_layout.addWidget(caption)
            card_layout.addWidget(value)
            metrics.addWidget(card, 1)
        layout.addLayout(metrics)

        self.folder_summary_label = QLabel()
        self.folder_summary_label.setObjectName("homeFolderSummary")
        layout.addWidget(self.folder_summary_label)

        media_row = QHBoxLayout()
        media_row.setSpacing(12)
        self.recent_tracks_table, self.recent_tracks_empty = self._create_table(
            "homeRecentTracksTable", ["TRACK", "ARTIST", "ADDED"]
        )
        self.recent_tracks_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.recent_tracks_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.recent_tracks_table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.recent_tracks_table.itemSelectionChanged.connect(
            self._update_play_added_track_button
        )
        self.play_added_track_button = QPushButton("Play selected")
        self.play_added_track_button.setObjectName("homePlayAddedTrackButton")
        self.play_added_track_button.setEnabled(False)
        self.play_added_track_button.clicked.connect(
            lambda checked=False: self._play_selected_added_track()
        )

        self.recent_movies_table, self.recent_movies_empty = self._create_table(
            "homeRecentMoviesTable", ["MOVIE", "YEAR", "ADDED"]
        )
        self.recent_movies_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.recent_movies_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.recent_movies_table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.recent_movies_table.itemSelectionChanged.connect(
            self._update_open_recent_movie_button
        )
        self.open_recent_movie_button = QPushButton("Open in Cinema")
        self.open_recent_movie_button.setObjectName("homeOpenRecentMovieButton")
        self.open_recent_movie_button.setEnabled(False)
        self.open_recent_movie_button.clicked.connect(
            lambda checked=False: self._open_selected_recent_movie()
        )

        media_row.addWidget(
            self._section_panel(
                "RECENTLY ADDED MUSIC",
                self.recent_tracks_table,
                self.recent_tracks_empty,
                action_button=self.play_added_track_button,
            ),
            1,
        )
        media_row.addWidget(
            self._section_panel(
                "RECENTLY ADDED MOVIES",
                self.recent_movies_table,
                self.recent_movies_empty,
                action_button=self.open_recent_movie_button,
            ),
            1,
        )
        layout.addLayout(media_row)

        self.recent_listening_table, self.recent_listening_empty = self._create_table(
            "homeRecentListeningTable", ["TRACK", "ARTIST", "LISTENED", "PLAYED"]
        )
        self.recent_listening_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.recent_listening_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.recent_listening_table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.recent_listening_table.itemDoubleClicked.connect(
            lambda _item: self._play_selected_recent_track()
        )
        self.recent_listening_table.itemSelectionChanged.connect(
            self._update_play_recent_track_button
        )
        self.play_recent_track_button = QPushButton("Play again")
        self.play_recent_track_button.setObjectName("homePlayRecentTrackButton")
        self.play_recent_track_button.setEnabled(False)
        self.play_recent_track_button.clicked.connect(
            lambda checked=False: self._play_selected_recent_track()
        )
        layout.addWidget(
            self._section_panel(
                "RECENT LISTENING ACTIVITY",
                self.recent_listening_table,
                self.recent_listening_empty,
                action_button=self.play_recent_track_button,
            )
        )
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)

    @staticmethod
    def _create_table(object_name: str, headers: list[str]) -> tuple[QTableWidget, QLabel]:
        table = QTableWidget(0, len(headers))
        table.setObjectName(object_name)
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.setAlternatingRowColors(True)
        table.setMinimumHeight(142)
        empty = QLabel("Nothing here yet.")
        empty.setObjectName("homeEmptyState")
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty.setMinimumHeight(36)
        return table, empty

    @staticmethod
    def _section_panel(
        title: str,
        table: QTableWidget,
        empty: QLabel,
        *,
        action_button: QPushButton | None = None,
    ) -> QFrame:
        panel = QFrame()
        panel.setObjectName("homePanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(13, 12, 13, 13)
        layout.setSpacing(8)
        heading_row = QHBoxLayout()
        heading = QLabel(title)
        heading.setObjectName("homeSectionHeading")
        heading_row.addWidget(heading)
        heading_row.addStretch(1)
        if action_button is not None:
            heading_row.addWidget(action_button)
        layout.addLayout(heading_row)
        layout.addWidget(table)
        layout.addWidget(empty)
        return panel

    def _apply_styles(self) -> None:
        apply_workspace_theme(self, "home")

    def refresh(self) -> HomeDashboardData:
        """Refresh collection counts and all recent activity lists."""

        data = self.service.load()
        for key, value in (
            ("tracks", data.summary.tracks),
            ("artists", data.summary.artists),
            ("albums", data.summary.albums),
            ("movies", data.summary.movies),
            ("playlists", data.summary.playlists),
        ):
            self.metric_values[key].setText(f"{value:,}")
        self.folder_summary_label.setText(
            f"Using {data.summary.music_folders} music folder(s) and "
            f"{data.summary.movie_folders} movie folder(s)."
        )

        self._populate_continue_watching(data.continue_watching)
        self._populate_recent_tracks(data.recently_added_tracks)
        self._populate_recent_movies(data.recently_added_movies)
        self._populate_recent_listening(data.recent_listening)
        return data

    def _populate_recent_tracks(self, items) -> None:
        """Show recent tracks and retain their safe catalogue IDs for playback."""

        table = self.recent_tracks_table
        table.setRowCount(len(items))
        for row_index, track in enumerate(items):
            title_item = QTableWidgetItem(track.title)
            title_item.setData(Qt.ItemDataRole.UserRole, track.track_id)
            if track.track_id is None:
                title_item.setToolTip("This track is no longer available.")
            values = (
                title_item,
                QTableWidgetItem(track.artist),
                QTableWidgetItem(_format_datetime(track.added_at)),
            )
            for column, cell in enumerate(values):
                table.setItem(row_index, column, cell)

        table.setVisible(bool(items))
        self.recent_tracks_empty.setText(
            "No music has been added yet. Open Music to register a folder."
        )
        self.recent_tracks_empty.setVisible(not items)
        table.clearSelection()
        table.resizeColumnsToContents()
        self._update_play_added_track_button()

    def _populate_recent_movies(self, items) -> None:
        """Show recent movies and retain their safe catalogue IDs for Cinema."""

        table = self.recent_movies_table
        table.setRowCount(len(items))
        for row_index, movie in enumerate(items):
            title_item = QTableWidgetItem(movie.title)
            title_item.setData(Qt.ItemDataRole.UserRole, movie.movie_id)
            if movie.movie_id is None:
                title_item.setToolTip("This movie is no longer available.")
            values = (
                title_item,
                QTableWidgetItem(str(movie.year) if movie.year is not None else "—"),
                QTableWidgetItem(_format_datetime(movie.added_at)),
            )
            for column, cell in enumerate(values):
                table.setItem(row_index, column, cell)

        table.setVisible(bool(items))
        self.recent_movies_empty.setText(
            "No movies have been indexed yet. Open Cinema to add a folder."
        )
        self.recent_movies_empty.setVisible(not items)
        table.clearSelection()
        table.resizeColumnsToContents()
        self._update_open_recent_movie_button()

    @staticmethod
    def _selected_catalogue_id(table: QTableWidget) -> int | None:
        row = table.currentRow()
        item = table.item(row, 0) if row >= 0 else None
        value = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        return int(value) if value is not None else None

    def _update_play_added_track_button(self) -> None:
        self.play_added_track_button.setEnabled(
            self._selected_catalogue_id(self.recent_tracks_table) is not None
        )

    def _play_selected_added_track(self) -> None:
        track_id = self._selected_catalogue_id(self.recent_tracks_table)
        if track_id is not None:
            self.play_recent_track_requested.emit(track_id)

    def _update_open_recent_movie_button(self) -> None:
        self.open_recent_movie_button.setEnabled(
            self._selected_catalogue_id(self.recent_movies_table) is not None
        )

    def _open_selected_recent_movie(self) -> None:
        movie_id = self._selected_catalogue_id(self.recent_movies_table)
        if movie_id is not None:
            self.open_recent_movie_requested.emit(movie_id)

    def _populate_recent_listening(self, items) -> None:
        """Show listening snapshots and preserve a safe track ID for replay."""

        table = self.recent_listening_table
        table.setRowCount(len(items))
        for row_index, item in enumerate(items):
            title_item = QTableWidgetItem(item.title)
            title_item.setData(Qt.ItemDataRole.UserRole, item.track_id)
            if item.track_id is None:
                title_item.setToolTip("The original library track is no longer available.")
            values = (
                title_item,
                QTableWidgetItem(item.artist),
                QTableWidgetItem(_format_duration(item.listened_seconds)),
                QTableWidgetItem(_format_datetime(item.started_at)),
            )
            for column, cell in enumerate(values):
                table.setItem(row_index, column, cell)

        table.setVisible(bool(items))
        self.recent_listening_empty.setText(
            "Your recent listening activity will appear here."
        )
        self.recent_listening_empty.setVisible(not items)
        table.clearSelection()
        table.resizeColumnsToContents()
        self._update_play_recent_track_button()

    def _update_play_recent_track_button(self) -> None:
        row = self.recent_listening_table.currentRow()
        item = self.recent_listening_table.item(row, 0) if row >= 0 else None
        track_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        self.play_recent_track_button.setEnabled(track_id is not None)

    def _play_selected_recent_track(self) -> None:
        row = self.recent_listening_table.currentRow()
        if row < 0:
            return
        item = self.recent_listening_table.item(row, 0)
        track_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if track_id is not None:
            self.play_recent_track_requested.emit(int(track_id))

    def _populate_continue_watching(self, movies) -> None:
        table = self.continue_watching_table
        table.setRowCount(len(movies))
        for row_index, movie in enumerate(movies):
            title_item = QTableWidgetItem(movie.title)
            title_item.setData(Qt.ItemDataRole.UserRole, movie.movie_id)
            position = max(0.0, float(movie.position_seconds))
            runtime = (
                max(0.0, float(movie.runtime_seconds))
                if movie.runtime_seconds is not None
                else 0.0
            )
            if runtime > 0:
                percentage = int(min(position, runtime) / runtime * 100)
                progress = f"{percentage}% · {_format_runtime(position)}"
                remaining = _format_runtime(max(0.0, runtime - position))
            else:
                progress = f"Resume at {_format_runtime(position)}"
                remaining = "Unknown"
            last_played = (
                _format_datetime(movie.last_watched_at)
                if movie.last_watched_at is not None
                else "Previously played"
            )
            values = (
                title_item,
                QTableWidgetItem(progress),
                QTableWidgetItem(remaining),
                QTableWidgetItem(last_played),
            )
            for column, item in enumerate(values):
                table.setItem(row_index, column, item)

        table.setVisible(bool(movies))
        self.continue_watching_empty.setText(
            "No unfinished movies with saved progress. Start a movie in Cinema and "
            "MeloReel will keep its resume point here."
        )
        self.continue_watching_empty.setVisible(not movies)
        table.clearSelection()
        table.resizeColumnsToContents()
        self._update_resume_button()

    def _update_resume_button(self) -> None:
        self.resume_movie_button.setEnabled(
            self.continue_watching_table.currentRow() >= 0
        )

    def _resume_selected_movie(self) -> None:
        row = self.continue_watching_table.currentRow()
        if row < 0:
            return
        item = self.continue_watching_table.item(row, 0)
        movie_id = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if movie_id is not None:
            self.resume_movie_requested.emit(int(movie_id))

    @staticmethod
    def _populate_table(
        table: QTableWidget,
        empty_label: QLabel,
        rows: list[list[str]],
        empty_message: str,
    ) -> None:
        table.setRowCount(len(rows))
        for row_index, values in enumerate(rows):
            for column_index, value in enumerate(values):
                table.setItem(row_index, column_index, QTableWidgetItem(value))
        table.setVisible(bool(rows))
        empty_label.setText(empty_message)
        empty_label.setVisible(not rows)
        table.resizeColumnsToContents()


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
