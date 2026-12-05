"""Home dashboard with collection totals and recent media activity."""

from __future__ import annotations

from datetime import UTC, datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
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

from meloreel.dashboard.service import HomeDashboardData, HomeDashboardService
from meloreel.database.connection import Database


class HomeDashboardPage(QWidget):
    """Read-only Home dashboard for the user's local media collection."""

    navigate_requested = Signal(str)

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
        self.recent_movies_table, self.recent_movies_empty = self._create_table(
            "homeRecentMoviesTable", ["MOVIE", "YEAR", "ADDED"]
        )
        media_row.addWidget(
            self._section_panel("RECENTLY ADDED MUSIC", self.recent_tracks_table, self.recent_tracks_empty),
            1,
        )
        media_row.addWidget(
            self._section_panel("RECENTLY ADDED MOVIES", self.recent_movies_table, self.recent_movies_empty),
            1,
        )
        layout.addLayout(media_row)

        self.recent_listening_table, self.recent_listening_empty = self._create_table(
            "homeRecentListeningTable", ["TRACK", "ARTIST", "LISTENED", "PLAYED"]
        )
        layout.addWidget(
            self._section_panel(
                "RECENT LISTENING ACTIVITY",
                self.recent_listening_table,
                self.recent_listening_empty,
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
    def _section_panel(title: str, table: QTableWidget, empty: QLabel) -> QFrame:
        panel = QFrame()
        panel.setObjectName("homePanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(13, 12, 13, 13)
        layout.setSpacing(8)
        heading = QLabel(title)
        heading.setObjectName("homeSectionHeading")
        layout.addWidget(heading)
        layout.addWidget(table)
        layout.addWidget(empty)
        return panel

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QWidget { background: #101318; color: #F2F4F7; }
            QLabel#homeEyebrow, QLabel#homeMetricCaption, QLabel#homeSectionHeading {
                color: #8D98A8; font-size: 9px; font-weight: 700; letter-spacing: 1.0px;
            }
            QLabel#homeTitle { color: #FFFFFF; font-size: 28px; font-weight: 700; }
            QLabel#homeSubtitle, QLabel#homeFolderSummary, QLabel#homeEmptyState {
                color: #A5AFBC; font-size: 11px;
            }
            QFrame#homeMetricCard, QFrame#homePanel {
                background: #191F28; border: 1px solid #2A3340; border-radius: 9px;
            }
            QLabel#homeMetricValue { color: #63D6B0; font-size: 21px; font-weight: 700; }
            QTableWidget {
                background: #141920; alternate-background-color: #191F28;
                gridline-color: #2A3340; border: none; font-size: 10px;
            }
            QHeaderView::section {
                background: #202833; color: #AEB7C4; padding: 6px;
                border: none; font-size: 8px; font-weight: 700;
            }
            QTableWidget::item { padding: 5px; }
            QPushButton {
                background: #202833; color: #DCE3EB; border: 1px solid #34404F;
                border-radius: 6px; padding: 7px 10px; font-size: 10px;
            }
            QPushButton:hover { background: #2A3745; color: #FFFFFF; }
            QPushButton#refreshDashboardButton {
                background: #63D6B0; color: #101318; border: none; font-weight: 700;
            }
            QLabel#homeEmptyState { color: #758193; }
            """
        )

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

        self._populate_table(
            self.recent_tracks_table,
            self.recent_tracks_empty,
            [
                [item.title, item.artist, _format_datetime(item.added_at)]
                for item in data.recently_added_tracks
            ],
            "No music has been added yet. Open Music to register a folder.",
        )
        self._populate_table(
            self.recent_movies_table,
            self.recent_movies_empty,
            [
                [item.title, str(item.year) if item.year is not None else "—", _format_datetime(item.added_at)]
                for item in data.recently_added_movies
            ],
            "No movies have been indexed yet. Open Cinema to add a folder.",
        )
        self._populate_table(
            self.recent_listening_table,
            self.recent_listening_empty,
            [
                [
                    item.title,
                    item.artist,
                    _format_duration(item.listened_seconds),
                    _format_datetime(item.started_at),
                ]
                for item in data.recent_listening
            ],
            "Your recent listening activity will appear here.",
        )
        return data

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


def _format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    minutes, remainder = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {remainder:02d}s"
    return f"{remainder}s"
