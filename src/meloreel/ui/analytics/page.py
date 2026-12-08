"""Monthly listening and Cinema viewing dashboard."""

from __future__ import annotations

import calendar
from datetime import UTC, datetime, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from meloreel.ui.theme import apply_workspace_theme
from meloreel.analytics.service import ListeningAnalyticsService, MonthlyListeningReport
from meloreel.cinema.analytics import CinemaViewingAnalyticsService, MonthlyViewingReport
from meloreel.music.playback import PlaybackController
from meloreel.database.connection import Database


class AnalyticsPage(QWidget):
    """Show monthly listening and movie viewing patterns."""

    def __init__(
        self,
        database: Database,
        parent: QWidget | None = None,
        *,
        playback_controller: PlaybackController | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("analyticsPage")
        self.service = ListeningAnalyticsService(database)
        self.viewing_service = CinemaViewingAnalyticsService(database)
        self.playback_controller = playback_controller
        self._discovery_tracks = []
        now = datetime.now().astimezone()
        self.year = now.year
        self.month = now.month
        self._build_interface()
        self._apply_styles()
        self.refresh()

    def _build_interface(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setObjectName("analyticsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(42, 34, 42, 34)
        layout.setSpacing(18)

        header = QHBoxLayout()
        heading = QVBoxLayout()
        eyebrow = QLabel("MELOREEL  /  INSIGHTS")
        eyebrow.setObjectName("analyticsEyebrow")
        title = QLabel("Your entertainment, understood")
        title.setObjectName("analyticsTitle")
        subtitle = QLabel("Monthly listening and movie viewing patterns from your local history.")
        subtitle.setObjectName("analyticsSubtitle")
        heading.addWidget(eyebrow)
        heading.addWidget(title)
        heading.addWidget(subtitle)
        header.addLayout(heading, 1)

        month_controls = QHBoxLayout()
        self.previous_month_button = QPushButton("‹")
        self.previous_month_button.setObjectName("previousMonthButton")
        self.previous_month_button.setToolTip("Previous month")
        self.previous_month_button.clicked.connect(self.show_previous_month)
        self.month_label = QLabel()
        self.month_label.setObjectName("analyticsMonthLabel")
        self.month_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.next_month_button = QPushButton("›")
        self.next_month_button.setObjectName("nextMonthButton")
        self.next_month_button.setToolTip("Next month")
        self.next_month_button.clicked.connect(self.show_next_month)
        month_controls.addWidget(self.previous_month_button)
        month_controls.addWidget(self.month_label)
        month_controls.addWidget(self.next_month_button)
        header.addLayout(month_controls)
        layout.addLayout(header)

        metrics = QHBoxLayout()
        metrics.setSpacing(12)
        self.metric_values: dict[str, QLabel] = {}
        for key, label in (
            ("listening", "LISTENING TIME"),
            ("plays", "QUALIFIED PLAYS"),
            ("tracks", "UNIQUE TRACKS"),
            ("artists", "ARTISTS HEARD"),
        ):
            card = QFrame()
            card.setObjectName("analyticsMetricCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(17, 15, 17, 15)
            caption = QLabel(label)
            caption.setObjectName("analyticsMetricCaption")
            value = QLabel("0")
            value.setObjectName("analyticsMetricValue")
            value.setMinimumHeight(34)
            self.metric_values[key] = value
            card_layout.addWidget(caption)
            card_layout.addWidget(value)
            metrics.addWidget(card, 1)
        layout.addLayout(metrics)

        rankings = QHBoxLayout()
        rankings.setSpacing(14)
        self.top_tracks_table = self._create_table(
            "topTracksTable", ["TRACK", "ARTIST", "LISTENED", "PLAYS"]
        )
        self.top_artists_table = self._create_table(
            "topArtistsTable", ["ARTIST", "LISTENED", "PLAYS"]
        )
        rankings.addWidget(self._section_panel("MOST-PLAYED TRACKS", self.top_tracks_table), 3)
        rankings.addWidget(self._section_panel("TOP ARTISTS", self.top_artists_table), 2)
        layout.addLayout(rankings)

        secondary = QHBoxLayout()
        secondary.setSpacing(14)
        self.top_albums_table = self._create_table(
            "topAlbumsTable", ["ALBUM", "ARTIST", "LISTENED"]
        )
        self.genre_content = QVBoxLayout()
        self.genre_content.setSpacing(9)
        genre_host = QWidget()
        genre_host.setLayout(self.genre_content)
        secondary.addWidget(self._section_panel("TOP ALBUMS", self.top_albums_table), 3)
        secondary.addWidget(self._section_panel("GENRE BREAKDOWN", genre_host), 2)
        layout.addLayout(secondary)

        self.daily_table = self._create_table("dailyListeningTable", ["DAY", "LISTENING TIME"])
        layout.addWidget(self._section_panel("DAILY LISTENING", self.daily_table))

        discovery_content = QWidget()
        discovery_layout = QVBoxLayout(discovery_content)
        discovery_layout.setContentsMargins(0, 0, 0, 0)
        discovery_layout.setSpacing(10)
        discovery_controls = QHBoxLayout()
        self.discovery_view_combo = QComboBox()
        self.discovery_view_combo.setObjectName("listeningDiscoveryViewCombo")
        for label, value in (
            ("Recently Played", "recently_played"),
            ("Most Played", "most_played"),
            ("Least Played", "least_played"),
            ("Never Played", "never_played"),
            ("Most Listened", "most_listened"),
        ):
            self.discovery_view_combo.addItem(label, value)
        self.discovery_period_combo = QComboBox()
        self.discovery_period_combo.setObjectName("listeningDiscoveryPeriodCombo")
        for label, value in (
            ("All Time", None),
            ("Last 7 Days", 7),
            ("Last 30 Days", 30),
            ("Last 90 Days", 90),
        ):
            self.discovery_period_combo.addItem(label, value)
        self.refresh_discovery_button = QPushButton("Refresh")
        self.refresh_discovery_button.setObjectName("refreshListeningDiscoveryButton")
        self.refresh_discovery_button.clicked.connect(self.refresh_discovery)
        self.play_discovery_button = QPushButton("Play Selected")
        self.play_discovery_button.setObjectName("playSelectedDiscoveryButton")
        self.play_discovery_button.setEnabled(False)
        self.play_discovery_button.clicked.connect(self.play_selected_discovery_tracks)
        discovery_controls.addWidget(self.discovery_view_combo, 2)
        discovery_controls.addWidget(self.discovery_period_combo, 1)
        discovery_controls.addWidget(self.refresh_discovery_button)
        discovery_controls.addWidget(self.play_discovery_button)
        discovery_layout.addLayout(discovery_controls)

        self.discovery_table = self._create_table(
            "listeningDiscoveryTable",
            ["TRACK", "ARTIST", "PLAYS", "LISTENED", "LAST PLAYED"],
        )
        self.discovery_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.discovery_table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self.discovery_table.setMinimumHeight(230)
        self.discovery_table.itemSelectionChanged.connect(
            self._update_discovery_play_button
        )
        self.discovery_table.cellDoubleClicked.connect(self.play_discovery_row)
        discovery_layout.addWidget(self.discovery_table)
        self.discovery_status_label = QLabel(
            "Play counts use qualified listens. Date windows use recorded playback sessions."
        )
        self.discovery_status_label.setObjectName("analyticsSubtitle")
        self.discovery_status_label.setWordWrap(True)
        discovery_layout.addWidget(self.discovery_status_label)
        self.discovery_view_combo.currentIndexChanged.connect(self.refresh_discovery)
        self.discovery_period_combo.currentIndexChanged.connect(self.refresh_discovery)
        layout.addWidget(self._section_panel("LISTENING LIBRARY", discovery_content))

        viewing_metrics = QHBoxLayout()
        viewing_metrics.setSpacing(12)
        self.viewing_metric_values: dict[str, QLabel] = {}
        for key, label in (
            ("viewing", "VIEWING TIME"),
            ("sessions", "WATCH SESSIONS"),
            ("movies", "UNIQUE MOVIES"),
            ("completed", "COMPLETED SESSIONS"),
        ):
            card = QFrame()
            card.setObjectName("analyticsMetricCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(17, 15, 17, 15)
            caption = QLabel(label)
            caption.setObjectName("analyticsMetricCaption")
            value = QLabel("0")
            value.setObjectName("analyticsMetricValue")
            value.setMinimumHeight(34)
            self.viewing_metric_values[key] = value
            card_layout.addWidget(caption)
            card_layout.addWidget(value)
            viewing_metrics.addWidget(card, 1)
        viewing_metrics_host = QWidget()
        viewing_metrics_host.setLayout(viewing_metrics)
        layout.addWidget(self._section_panel("CINEMA VIEWING", viewing_metrics_host))

        viewing_rankings = QHBoxLayout()
        viewing_rankings.setSpacing(14)
        self.top_viewed_movies_table = self._create_table(
            "topViewedMoviesTable", ["MOVIE", "WATCHED", "SESSIONS", "COMPLETED"]
        )
        self.viewing_genre_content = QVBoxLayout()
        self.viewing_genre_content.setSpacing(9)
        viewing_genre_host = QWidget()
        viewing_genre_host.setLayout(self.viewing_genre_content)
        viewing_rankings.addWidget(
            self._section_panel("MOST-WATCHED MOVIES", self.top_viewed_movies_table), 3
        )
        viewing_rankings.addWidget(
            self._section_panel("VIEWING BY GENRE", viewing_genre_host), 2
        )
        layout.addLayout(viewing_rankings)

        self.daily_viewing_table = self._create_table(
            "dailyViewingTable", ["DAY", "VIEWING TIME"]
        )
        layout.addWidget(self._section_panel("DAILY VIEWING", self.daily_viewing_table))

        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)

    @staticmethod
    def _create_table(object_name: str, headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setObjectName(object_name)
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(True)
        table.setAlternatingRowColors(True)
        table.setMinimumHeight(190)
        return table

    @staticmethod
    def _section_panel(title: str, child: QWidget) -> QFrame:
        panel = QFrame()
        panel.setObjectName("analyticsPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(15, 14, 15, 15)
        layout.setSpacing(11)
        heading = QLabel(title)
        heading.setObjectName("analyticsSectionHeading")
        layout.addWidget(heading)
        layout.addWidget(child)
        return panel

    def _apply_styles(self) -> None:
        apply_workspace_theme(self, "analytics")

    def show_previous_month(self) -> None:
        if self.month == 1:
            self.year -= 1
            self.month = 12
        else:
            self.month -= 1
        self.refresh()

    def show_next_month(self) -> None:
        now = datetime.now().astimezone()
        if (self.year, self.month) >= (now.year, now.month):
            return
        if self.month == 12:
            self.year += 1
            self.month = 1
        else:
            self.month += 1
        self.refresh()

    def refresh(self) -> MonthlyListeningReport:
        report = self.service.monthly_report(self.year, self.month)
        self.month_label.setText(f"{calendar.month_name[self.month]} {self.year}")
        now = datetime.now().astimezone()
        self.next_month_button.setEnabled((self.year, self.month) < (now.year, now.month))
        self.metric_values["listening"].setText(_format_duration(report.listened_seconds))
        self.metric_values["plays"].setText(f"{report.qualified_plays:,}")
        self.metric_values["tracks"].setText(f"{report.unique_tracks:,}")
        self.metric_values["artists"].setText(f"{report.unique_artists:,}")

        self._populate_table(
            self.top_tracks_table,
            [
                [item.label, item.secondary or "Unknown Artist", _format_duration(item.listened_seconds), str(item.plays)]
                for item in report.top_tracks
            ],
        )
        self._populate_table(
            self.top_artists_table,
            [[item.label, _format_duration(item.listened_seconds), str(item.plays)] for item in report.top_artists],
        )
        self._populate_table(
            self.top_albums_table,
            [
                [item.label, item.secondary or "Unknown Artist", _format_duration(item.listened_seconds)]
                for item in report.top_albums
            ],
        )
        self._populate_genres(report)
        self.refresh_discovery()
        self._populate_table(
            self.daily_table,
            [[item.day.strftime("%a, %d %b"), _format_duration(item.listened_seconds)] for item in report.daily],
        )
        viewing_report = self.viewing_service.monthly_report(self.year, self.month)
        self._populate_viewing_report(viewing_report)
        return report

    def refresh_discovery(self, *_args) -> None:
        view = str(self.discovery_view_combo.currentData() or "recently_played")
        days = self.discovery_period_combo.currentData()
        played_since = (
            datetime.now(UTC) - timedelta(days=int(days))
            if days is not None
            else None
        )
        insights = self.service.track_insights(
            view=view,
            limit=100,
            played_since=played_since,
        )
        self._discovery_tracks = [item.track for item in insights]
        self.discovery_table.setSortingEnabled(False)
        self.discovery_table.setRowCount(len(insights))
        for row_index, insight in enumerate(insights):
            last_played = (
                insight.last_played_at.astimezone().strftime("%Y-%m-%d %H:%M")
                if insight.last_played_at is not None
                else "Never"
            )
            values = [
                insight.track.title,
                insight.track.artist,
                f"{insight.play_count:,}",
                _format_duration(insight.listened_seconds),
                last_played,
            ]
            for column_index, value in enumerate(values):
                self.discovery_table.setItem(
                    row_index,
                    column_index,
                    QTableWidgetItem(value),
                )
        self.discovery_table.resizeColumnsToContents()
        self._update_discovery_play_button()

        view_label = self.discovery_view_combo.currentText()
        period_label = self.discovery_period_combo.currentText()
        if insights:
            self.discovery_status_label.setText(
                f"{len(insights):,} tracks shown · {view_label} · {period_label}. "
                "Play counts use qualified plays; listening time includes all recorded progress."
            )
        elif view == "never_played":
            self.discovery_status_label.setText(
                "No tracks match this view. With a date window selected, this means no "
                "recorded listening session in that period."
            )
        else:
            self.discovery_status_label.setText(
                f"No tracks found for {view_label.casefold()} in {period_label.casefold()}."
            )

    def _update_discovery_play_button(self) -> None:
        selected = bool(self.discovery_table.selectionModel().selectedRows())
        self.play_discovery_button.setEnabled(
            selected and self.playback_controller is not None
        )

    def play_selected_discovery_tracks(self) -> None:
        if self.playback_controller is None:
            return
        selected_rows = sorted(
            {index.row() for index in self.discovery_table.selectionModel().selectedRows()}
        )
        tracks = [
            self._discovery_tracks[index]
            for index in selected_rows
            if 0 <= index < len(self._discovery_tracks)
        ]
        if not tracks:
            return
        self.playback_controller.play_queue(tracks, 0, preserve_order=True)
        self.discovery_status_label.setText(
            f"Queued {len(tracks):,} selected track(s) in the displayed order."
        )

    def play_discovery_row(self, row: int, _column: int = 0) -> None:
        if self.playback_controller is None or not 0 <= row < len(self._discovery_tracks):
            return
        self.playback_controller.play_queue(
            list(self._discovery_tracks),
            row,
            preserve_order=True,
        )
        self.discovery_status_label.setText(
            f"Playing from listening discovery: {self._discovery_tracks[row].title}"
        )

    @staticmethod
    def _populate_table(table: QTableWidget, rows: list[list[str]]) -> None:
        table.setRowCount(len(rows))
        for row_index, values in enumerate(rows):
            for column_index, value in enumerate(values):
                table.setItem(row_index, column_index, QTableWidgetItem(value))
        table.resizeColumnsToContents()

    def _populate_genres(self, report: MonthlyListeningReport) -> None:
        while self.genre_content.count():
            item = self.genre_content.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if not report.top_genres:
            empty = QLabel("No classified genre listening yet.")
            empty.setObjectName("analyticsSubtitle")
            self.genre_content.addWidget(empty)
            return
        max_seconds = max(item.listened_seconds for item in report.top_genres) or 1.0
        for item in report.top_genres[:6]:
            row = QVBoxLayout()
            row.setSpacing(4)
            heading = QHBoxLayout()
            name = QLabel(item.label)
            name.setObjectName("analyticsGenreName")
            duration = QLabel(_format_duration(item.listened_seconds))
            duration.setObjectName("analyticsSubtitle")
            heading.addWidget(name, 1)
            heading.addWidget(duration)
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setRange(0, 100)
            bar.setValue(int(item.listened_seconds / max_seconds * 100))
            row.addLayout(heading)
            row.addWidget(bar)
            host = QWidget()
            host.setLayout(row)
            self.genre_content.addWidget(host)
        self.genre_content.addStretch(1)


    def _populate_viewing_report(self, report: MonthlyViewingReport) -> None:
        self.viewing_metric_values["viewing"].setText(
            _format_duration(report.watched_seconds)
        )
        self.viewing_metric_values["sessions"].setText(f"{report.sessions:,}")
        self.viewing_metric_values["movies"].setText(f"{report.unique_movies:,}")
        self.viewing_metric_values["completed"].setText(
            f"{report.completed_sessions:,}"
        )
        self._populate_table(
            self.top_viewed_movies_table,
            [
                [
                    item.title,
                    _format_duration(item.watched_seconds),
                    f"{item.sessions:,}",
                    f"{item.completions:,}",
                ]
                for item in report.top_movies
            ],
        )
        self._populate_viewing_genres(report)
        self._populate_table(
            self.daily_viewing_table,
            [
                [item.day.strftime("%a, %d %b"), _format_duration(item.watched_seconds)]
                for item in report.daily
            ],
        )

    def _populate_viewing_genres(self, report: MonthlyViewingReport) -> None:
        while self.viewing_genre_content.count():
            item = self.viewing_genre_content.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        if not report.top_genres:
            empty = QLabel("No genre-tagged viewing activity this month.")
            empty.setObjectName("analyticsSubtitle")
            self.viewing_genre_content.addWidget(empty)
            return
        max_seconds = max(item.watched_seconds for item in report.top_genres) or 1.0
        for item in report.top_genres[:6]:
            row = QVBoxLayout()
            row.setSpacing(4)
            heading = QHBoxLayout()
            name = QLabel(item.label)
            name.setObjectName("analyticsGenreName")
            duration = QLabel(_format_duration(item.watched_seconds))
            duration.setObjectName("analyticsSubtitle")
            heading.addWidget(name, 1)
            heading.addWidget(duration)
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setRange(0, 100)
            bar.setValue(int(item.watched_seconds / max_seconds * 100))
            row.addLayout(heading)
            row.addWidget(bar)
            host = QWidget()
            host.setLayout(row)
            self.viewing_genre_content.addWidget(host)
        self.viewing_genre_content.addStretch(1)

def _format_duration(seconds: float) -> str:
    total_seconds = max(0, int(round(seconds)))
    if total_seconds < 60:
        return f"{total_seconds}s" if total_seconds else "0m"
    total_minutes = total_seconds // 60
    hours, minutes = divmod(total_minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"
