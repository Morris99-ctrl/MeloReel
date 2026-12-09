"""Movie library page: scan, browse, rate, watchlist and play local films."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
)

from meloreel.ui.theme import apply_workspace_theme
from meloreel.cinema.library import MovieLibraryService, MovieListItem, MovieScanProgress, MovieScanResult
from meloreel.cinema.collections import MovieCollectionService
from meloreel.cinema.recommendations import MovieRecommendationService
from meloreel.cinema.watch_history import MovieWatchService
from meloreel.cinema.library_audit import MovieLibraryAuditProgress
from meloreel.database.connection import Database
from meloreel.ui.cinema.library_audit_dialog import MovieLibraryAuditDialog
from meloreel.ui.cinema.library_audit_worker import MovieLibraryAuditWorker
from meloreel.ui.cinema.player_dialog import MoviePlayerDialog
from meloreel.ui.cinema.scan_worker import MovieScanWorker

logger = logging.getLogger("meloreel.ui.cinema.page")


class CinemaLibraryPage(QWidget):
    """Browse and manage a local movie catalogue."""

    playback_started = Signal()
    audio_state_changed = Signal(str)
    status_message = Signal(str)

    def __init__(
        self,
        database: Database,
        artwork_directory: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.database = database
        self.service = MovieLibraryService(database, artwork_directory / "movies")
        self.collection_service = MovieCollectionService(database)
        self.watch_service = MovieWatchService(database)
        self.recommendation_service = MovieRecommendationService(database)
        recovered = self.watch_service.recover_interrupted_sessions()
        if recovered:
            logger.warning("Closed %s interrupted movie watch session(s).", recovered)
        self.thread_pool = QThreadPool(self)
        self._active_worker: MovieScanWorker | None = None
        self._active_audit_worker: MovieLibraryAuditWorker | None = None
        self._player_dialog: MoviePlayerDialog | None = None
        self._movies: dict[int, MovieListItem] = {}

        self.setObjectName("cinemaPage")
        self._build_interface()
        self._refresh_locations()
        self._refresh_movies()
        self._apply_styles()

    def _build_interface(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(38, 32, 38, 28)
        root.setSpacing(12)

        eyebrow = QLabel("MELOREEL  /  CINEMA")
        eyebrow.setObjectName("eyebrow")
        title = QLabel("Your movie library")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Scan local movie folders, keep your watchlist and resume where you stopped.")
        subtitle.setObjectName("pageSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(eyebrow)
        root.addWidget(title)
        root.addWidget(subtitle)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.location_combo = QComboBox(self)
        self.location_combo.setObjectName("movieLocationCombo")
        self.location_combo.setMinimumWidth(210)
        self.location_combo.currentIndexChanged.connect(self._on_location_changed)
        self.add_folder_button = QPushButton("+ Add Movie Folder")
        self.add_folder_button.setObjectName("addMovieFolderButton")
        self.add_folder_button.clicked.connect(self._choose_movie_folder)
        self.relocate_folder_button = QPushButton("Relocate Folder")
        self.relocate_folder_button.setObjectName("relocateMovieFolderButton")
        self.relocate_folder_button.setToolTip(
            "Update this library when its folder has moved. Keep the internal folder structure."
        )
        self.relocate_folder_button.clicked.connect(self._relocate_selected_location)
        self.scan_button = QPushButton("Scan Selected")
        self.scan_button.setObjectName("scanMovieFolderButton")
        self.scan_button.clicked.connect(self._scan_selected_location)
        self.audit_button = QPushButton("Audit Library")
        self.audit_button.setObjectName("auditMovieLibraryButton")
        self.audit_button.setToolTip(
            "Check movie files, metadata and local posters without changing anything."
        )
        self.audit_button.clicked.connect(self._audit_library)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self._refresh_movies)
        toolbar.addWidget(self.location_combo, 1)
        toolbar.addWidget(self.add_folder_button)
        toolbar.addWidget(self.relocate_folder_button)
        toolbar.addWidget(self.scan_button)
        toolbar.addWidget(self.audit_button)
        toolbar.addWidget(self.refresh_button)
        root.addLayout(toolbar)

        filters = QHBoxLayout()
        self.search_input = QLineEdit(self)
        self.search_input.setObjectName("movieSearchInput")
        self.search_input.setPlaceholderText("Search movie titles and descriptions…")
        self.search_input.textChanged.connect(self._refresh_movies)
        self.filter_combo = QComboBox(self)
        self.filter_combo.setObjectName("movieFilterCombo")
        self.filter_combo.addItem("All movies", "all")
        self.filter_combo.addItem("Continue Watching", "continue_watching")
        self.filter_combo.addItem("Watchlist", "watchlist")
        self.filter_combo.addItem("Watched", "watched")
        self.filter_combo.addItem("Not watched", "unwatched")
        self.filter_combo.currentIndexChanged.connect(self._refresh_movies)
        self.genre_combo = QComboBox(self)
        self.genre_combo.setObjectName("movieGenreCombo")
        self.genre_combo.setMinimumWidth(115)
        self.genre_combo.addItem("All genres", None)
        self.genre_combo.currentIndexChanged.connect(self._refresh_movies)
        self.year_combo = QComboBox(self)
        self.year_combo.setObjectName("movieYearCombo")
        self.year_combo.setMinimumWidth(95)
        self.year_combo.addItem("All years", None)
        self.year_combo.currentIndexChanged.connect(self._refresh_movies)
        self.sort_combo = QComboBox(self)
        self.sort_combo.setObjectName("movieSortCombo")
        self.sort_combo.setMinimumWidth(135)
        self.sort_combo.addItem("Title (A–Z)", "title")
        self.sort_combo.addItem("Recently added", "recently_added")
        self.sort_combo.addItem("Recently watched", "recently_watched")
        self.sort_combo.addItem("Most watched", "most_watched")
        self.sort_combo.addItem("Highest rated", "highest_rated")
        self.sort_combo.addItem("Release year", "year")
        self.sort_combo.addItem("Collection order", "collection_order")
        self.sort_combo.currentIndexChanged.connect(self._refresh_movies)
        filters.addWidget(self.search_input, 1)
        filters.addWidget(self.filter_combo)
        filters.addWidget(self.genre_combo)
        filters.addWidget(self.year_combo)
        filters.addWidget(self.sort_combo)
        root.addLayout(filters)

        collection_bar = QHBoxLayout()
        self.collection_combo = QComboBox(self)
        self.collection_combo.setObjectName("movieCollectionCombo")
        self.collection_combo.setMinimumWidth(190)
        self.collection_combo.currentIndexChanged.connect(self._on_collection_changed)
        self.collection_sort_combo = QComboBox(self)
        self.collection_sort_combo.setObjectName("movieCollectionSortCombo")
        self.collection_sort_combo.setMinimumWidth(135)
        self.collection_sort_combo.addItem("Name (A–Z)", "name")
        self.collection_sort_combo.addItem("Recently added", "recently_added")
        self.collection_sort_combo.addItem("Largest collection", "largest")
        self.collection_sort_combo.addItem("Most watched", "most_watched")
        self.collection_sort_combo.addItem("Most complete", "completion")
        self.collection_sort_combo.currentIndexChanged.connect(
            lambda _index: self._refresh_collections()
        )
        self.manage_collections_button = QPushButton("Manage collections")
        self.manage_collections_button.setObjectName("manageMovieCollectionsButton")
        self.manage_collections_button.clicked.connect(self._manage_collections)
        self.add_to_collection_button = QPushButton("Add selected")
        self.add_to_collection_button.setObjectName("addMovieToCollectionButton")
        self.add_to_collection_button.clicked.connect(self._add_selected_to_collection)
        self.remove_from_collection_button = QPushButton("Remove selected")
        self.remove_from_collection_button.setObjectName("removeMovieFromCollectionButton")
        self.remove_from_collection_button.clicked.connect(self._remove_selected_from_collection)
        self.move_collection_up_button = QPushButton("Move up")
        self.move_collection_up_button.setObjectName("moveCollectionMovieUpButton")
        self.move_collection_up_button.clicked.connect(lambda: self._move_selected_collection_movie(-1))
        self.move_collection_down_button = QPushButton("Move down")
        self.move_collection_down_button.setObjectName("moveCollectionMovieDownButton")
        self.move_collection_down_button.clicked.connect(lambda: self._move_selected_collection_movie(1))
        collection_bar.addWidget(QLabel("Collection"))
        collection_bar.addWidget(self.collection_combo, 1)
        collection_bar.addWidget(QLabel("Sort"))
        collection_bar.addWidget(self.collection_sort_combo)
        collection_bar.addWidget(self.manage_collections_button)
        collection_bar.addWidget(self.add_to_collection_button)
        collection_bar.addWidget(self.remove_from_collection_button)
        collection_bar.addWidget(self.move_collection_up_button)
        collection_bar.addWidget(self.move_collection_down_button)
        root.addLayout(collection_bar)

        self.collection_summary_label = QLabel(
            "Select a collection to see its viewing progress and activity."
        )
        self.collection_summary_label.setObjectName("movieCollectionSummaryLabel")
        self.collection_summary_label.setWordWrap(True)
        root.addWidget(self.collection_summary_label)
        self.collection_progress_bar = QProgressBar(self)
        self.collection_progress_bar.setObjectName("movieCollectionProgressBar")
        self.collection_progress_bar.setRange(0, 100)
        self.collection_progress_bar.setValue(0)
        self.collection_progress_bar.setFormat("0% complete")
        self.collection_progress_bar.hide()
        root.addWidget(self.collection_progress_bar)

        self.stats_label = QLabel("")
        self.stats_label.setObjectName("movieStatsLabel")
        root.addWidget(self.stats_label)

        self.scan_progress = QProgressBar(self)
        self.scan_progress.setObjectName("movieScanProgress")
        self.scan_progress.setRange(0, 1)
        self.scan_progress.setValue(0)
        self.scan_progress.hide()
        root.addWidget(self.scan_progress)

        self.status_label = QLabel("No movie folders added yet.")
        self.status_label.setObjectName("movieStatusLabel")
        root.addWidget(self.status_label)

        content = QHBoxLayout()
        content.setSpacing(14)
        table_frame = QFrame(self)
        table_frame.setObjectName("movieTableFrame")
        table_layout = QVBoxLayout(table_frame)
        table_layout.setContentsMargins(10, 10, 10, 10)
        self.movies_table = QTableWidget(0, 8, table_frame)
        self.movies_table.setObjectName("moviesTable")
        self.movies_table.setHorizontalHeaderLabels(
            ["Movie", "Year", "Runtime", "Genres", "Progress", "Rating", "Sessions", "Time watched"]
        )
        self.movies_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.movies_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.movies_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.movies_table.setAlternatingRowColors(True)
        self.movies_table.verticalHeader().setVisible(False)
        header = self.movies_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for index in range(1, 8):
            header.setSectionResizeMode(index, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionsClickable(False)
        self.movies_table.itemSelectionChanged.connect(self._selection_changed)
        self.movies_table.cellDoubleClicked.connect(lambda _row, _column: self._play_selected())
        table_layout.addWidget(self.movies_table)
        content.addWidget(table_frame, 3)

        detail_frame = QFrame(self)
        detail_frame.setObjectName("movieDetailFrame")
        detail_layout = QVBoxLayout(detail_frame)
        detail_layout.setContentsMargins(15, 15, 15, 15)
        detail_layout.setSpacing(8)
        self.poster_label = QLabel("🎬")
        self.poster_label.setObjectName("moviePoster")
        self.poster_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster_label.setFixedSize(150, 215)
        detail_layout.addWidget(self.poster_label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.detail_title = QLabel("Select a movie")
        self.detail_title.setObjectName("movieDetailTitle")
        self.detail_title.setWordWrap(True)
        self.detail_meta = QLabel("Your movie details will appear here.")
        self.detail_meta.setObjectName("movieDetailMeta")
        self.detail_meta.setWordWrap(True)
        self.detail_overview = QLabel("")
        self.detail_overview.setObjectName("movieDetailOverview")
        self.detail_overview.setWordWrap(True)
        self.detail_overview.setMinimumHeight(65)
        detail_layout.addWidget(self.detail_title)
        detail_layout.addWidget(self.detail_meta)
        self.resume_progress_label = QLabel("")
        self.resume_progress_label.setObjectName("movieResumeProgressLabel")
        self.resume_progress_label.setWordWrap(True)
        self.resume_progress_label.hide()
        self.resume_progress_bar = QProgressBar(self)
        self.resume_progress_bar.setObjectName("movieResumeProgressBar")
        self.resume_progress_bar.setRange(0, 100)
        self.resume_progress_bar.setTextVisible(True)
        self.resume_progress_bar.hide()
        detail_layout.addWidget(self.resume_progress_label)
        detail_layout.addWidget(self.resume_progress_bar)
        detail_layout.addWidget(self.detail_overview, 1)

        self.play_button = QPushButton("▶  Play movie")
        self.play_button.setObjectName("playMovieButton")
        self.play_button.clicked.connect(self._play_selected)
        self.watchlist_button = QPushButton("Add to watchlist")
        self.watchlist_button.setObjectName("watchlistMovieButton")
        self.watchlist_button.clicked.connect(self._toggle_watchlist)
        self.watched_button = QPushButton("Mark watched")
        self.watched_button.setObjectName("markWatchedButton")
        self.watched_button.clicked.connect(self._toggle_watched)
        self.rate_button = QPushButton("Rate movie")
        self.rate_button.setObjectName("rateMovieButton")
        self.rate_button.clicked.connect(self._rate_selected)
        self.history_button = QPushButton("Watch history")
        self.history_button.setObjectName("watchHistoryButton")
        self.history_button.clicked.connect(self._show_watch_history)
        self.recommendations_button = QPushButton("For you")
        self.recommendations_button.setObjectName("movieRecommendationsButton")
        self.recommendations_button.clicked.connect(self._show_recommendations)
        for button in (
            self.play_button, self.watchlist_button, self.watched_button,
            self.rate_button, self.history_button,
        ):
            button.setEnabled(False)
            detail_layout.addWidget(button)
        detail_layout.addWidget(self.recommendations_button)
        content.addWidget(detail_frame, 1)
        root.addLayout(content, 1)

    def _apply_styles(self) -> None:
        apply_workspace_theme(self, "cinema")

    def _refresh_locations(self, preferred_id: int | None = None) -> None:
        current_id = preferred_id if preferred_id is not None else self.location_combo.currentData()
        locations = self.service.list_locations()
        self.location_combo.blockSignals(True)
        self.location_combo.clear()
        self.location_combo.addItem("All movie folders", None)
        for location_id, path in locations:
            self.location_combo.addItem(path, location_id)
        if current_id is not None:
            index = self.location_combo.findData(current_id)
            if index >= 0:
                self.location_combo.setCurrentIndex(index)
        self.location_combo.blockSignals(False)
        self.relocate_folder_button.setEnabled(
            self.location_combo.currentData() is not None
            and self._active_worker is None
            and self._active_audit_worker is None
        )
        self.scan_button.setEnabled(
            self.location_combo.currentData() is not None and self._active_worker is None
        )
        self._refresh_filter_options()
        self._refresh_collections()

    def _refresh_collections(self, preferred_id: int | None = None) -> None:
        current_id = preferred_id if preferred_id is not None else self.collection_combo.currentData()
        sort_by = str(self.collection_sort_combo.currentData() or "name")
        collections = self.collection_service.list_collections(sort_by=sort_by)
        self.collection_combo.blockSignals(True)
        self.collection_combo.clear()
        self.collection_combo.addItem("All movies", None)
        for collection in collections:
            self.collection_combo.addItem(
                f"{collection.name} ({collection.available_count}/{collection.movie_count} available)",
                collection.id,
            )
        if current_id is not None:
            index = self.collection_combo.findData(current_id)
            if index >= 0:
                self.collection_combo.setCurrentIndex(index)
        self.collection_combo.blockSignals(False)
        if self.collection_combo.currentData() is None and self.sort_combo.currentData() == "collection_order":
            self.sort_combo.blockSignals(True)
            self.sort_combo.setCurrentIndex(self.sort_combo.findData("title"))
            self.sort_combo.blockSignals(False)
        self._refresh_collection_summary(collections)
        self._update_collection_controls()

    def _refresh_collection_summary(self, collections=None) -> None:
        if collections is None:
            sort_by = str(self.collection_sort_combo.currentData() or "name")
            collections = self.collection_service.list_collections(sort_by=sort_by)
        selected_id = self.collection_combo.currentData()
        selected = next(
            (item for item in collections if item.id == selected_id),
            None,
        )
        if selected is None:
            self.collection_summary_label.setText(
                "Select a collection to see its viewing progress and activity."
            )
            self.collection_progress_bar.hide()
            return

        self.collection_summary_label.setText(
            f"{selected.name}  ·  {selected.movie_count} saved titles  ·  "
            f"{selected.available_count} available  ·  {selected.watched_count} watched  ·  "
            f"{selected.in_progress_count} in progress  ·  {selected.not_started_count} not started  ·  "
            f"{selected.session_count} sessions  ·  "
            f"{_format_runtime(selected.total_watched_seconds)} watched across all folders"
        )
        self.collection_progress_bar.setValue(round(selected.completion_percent))
        self.collection_progress_bar.setFormat(
            f"{selected.completion_percent:.0f}% complete"
        )
        self.collection_progress_bar.setToolTip(
            f"{selected.watched_count} of {selected.available_count} available movies watched."
        )
        self.collection_progress_bar.show()

    def _on_collection_changed(self, *_args) -> None:
        selected_collection = self.collection_combo.currentData()
        current_sort = self.sort_combo.currentData()
        if selected_collection is not None and current_sort == "title":
            target_sort = "collection_order"
        elif selected_collection is None and current_sort == "collection_order":
            target_sort = "title"
        else:
            target_sort = current_sort
        self.sort_combo.blockSignals(True)
        index = self.sort_combo.findData(target_sort)
        if index >= 0:
            self.sort_combo.setCurrentIndex(index)
        self.sort_combo.blockSignals(False)
        self._refresh_collection_summary()
        self._refresh_movies()

    def _refresh_filter_options(self) -> None:
        location_id = self.location_combo.currentData()
        selected_location = int(location_id) if location_id is not None else None
        current_genre, current_year = self.genre_combo.currentData(), self.year_combo.currentData()

        self.genre_combo.blockSignals(True)
        self.genre_combo.clear()
        self.genre_combo.addItem("All genres", None)
        for genre in self.service.list_genres(location_id=selected_location):
            self.genre_combo.addItem(genre, genre)
        genre_index = self.genre_combo.findData(current_genre)
        self.genre_combo.setCurrentIndex(genre_index if genre_index >= 0 else 0)
        self.genre_combo.blockSignals(False)

        self.year_combo.blockSignals(True)
        self.year_combo.clear()
        self.year_combo.addItem("All years", None)
        for year in self.service.list_years(location_id=selected_location):
            self.year_combo.addItem(str(year), year)
        year_index = self.year_combo.findData(current_year)
        self.year_combo.setCurrentIndex(year_index if year_index >= 0 else 0)
        self.year_combo.blockSignals(False)

    def _on_location_changed(self, *_args) -> None:
        has_selected_location = self.location_combo.currentData() is not None
        workers_idle = (
            self._active_worker is None and self._active_audit_worker is None
        )
        self.scan_button.setEnabled(has_selected_location and workers_idle)
        self.relocate_folder_button.setEnabled(has_selected_location and workers_idle)
        self._refresh_filter_options()
        self._refresh_movies()

    def _refresh_movies(self, *_args) -> None:
        location_id = self.location_combo.currentData()
        selected_location = int(location_id) if location_id is not None else None
        filter_mode = str(self.filter_combo.currentData() or "all")
        genre_value, year_value = self.genre_combo.currentData(), self.year_combo.currentData()
        sort_by = str(self.sort_combo.currentData() or "title")
        movies = self.service.list_movies(
            location_id=selected_location,
            filter_mode=filter_mode,
            search=self.search_input.text() if hasattr(self, "search_input") else "",
            genre=str(genre_value) if genre_value else None,
            year=int(year_value) if year_value is not None else None,
            sort_by=sort_by,
            collection_id=(
                int(self.collection_combo.currentData())
                if self.collection_combo.currentData() is not None else None
            ),
        )
        stats = self.service.get_statistics(location_id=selected_location)
        total_watched = (
            _format_runtime(stats.total_watched_seconds)
            if stats.total_watched_seconds > 0 else "0:00"
        )
        self.stats_label.setText(
            f"{stats.movie_count:,} movies  ·  {stats.watched_count:,} watched  ·  "
            f"{stats.watchlist_count:,} watchlisted  ·  {stats.session_count:,} sessions  ·  "
            f"{total_watched} total watched"
        )
        selected_id = self._selected_movie_id()
        self._movies = {movie.id: movie for movie in movies}
        self.movies_table.setSortingEnabled(False)
        self.movies_table.setRowCount(len(movies))
        for row, movie in enumerate(movies):
            title_item = QTableWidgetItem(movie.title)
            title_item.setData(Qt.ItemDataRole.UserRole, movie.id)
            progress_item = QTableWidgetItem(_movie_progress_text(movie))
            progress_item.setToolTip(_movie_progress_tooltip(movie))
            sessions_item = QTableWidgetItem(str(movie.watch_count) if movie.watch_count else "—")
            sessions_item.setToolTip(f"{movie.watch_count:,} recorded watch session(s).")
            watched_time_item = QTableWidgetItem(
                _format_runtime(movie.total_watched_seconds)
                if movie.total_watched_seconds > 0 else "—"
            )
            watched_time_item.setToolTip(
                f"{movie.total_watched_seconds:,.0f} seconds of recorded watch time."
            )
            values = [
                title_item,
                QTableWidgetItem(str(movie.year) if movie.year else "—"),
                QTableWidgetItem(_format_runtime(movie.runtime_seconds)),
                QTableWidgetItem(", ".join(movie.genres) if movie.genres else "—"),
                progress_item,
                QTableWidgetItem(f"{movie.user_rating:.1f}/10" if movie.user_rating is not None else "—"),
                sessions_item,
                watched_time_item,
            ]
            for column, item in enumerate(values):
                if column > 0:
                    item.setData(Qt.ItemDataRole.UserRole, movie.id)
                self.movies_table.setItem(row, column, item)
        if selected_id in self._movies:
            self._select_movie_id(selected_id)
        elif movies:
            self.movies_table.selectRow(0)
        self._selection_changed()
        self.status_label.setText(f"{len(movies):,} movie file(s) in this view.")

    def _selected_movie_id(self) -> int | None:
        row = self.movies_table.currentRow() if hasattr(self, "movies_table") else -1
        if row < 0:
            return None
        item = self.movies_table.item(row, 0)
        value = item.data(Qt.ItemDataRole.UserRole) if item else None
        return int(value) if value is not None else None

    def _select_movie_id(self, movie_id: int) -> None:
        for row in range(self.movies_table.rowCount()):
            item = self.movies_table.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == movie_id:
                self.movies_table.selectRow(row)
                return

    def _selection_changed(self) -> None:
        movie_id = self._selected_movie_id()
        self._show_movie_details(self._movies.get(movie_id) if movie_id is not None else None)
        self._update_collection_controls()

    def _update_collection_controls(self) -> None:
        selected = self._selected_movie_id() is not None
        collection_id = self.collection_combo.currentData()
        row = self.movies_table.currentRow()
        in_collection = collection_id is not None
        unfiltered_view = (
            not self.search_input.text().strip()
            and self.filter_combo.currentData() == "all"
            and self.genre_combo.currentData() is None
            and self.year_combo.currentData() is None
            and self.location_combo.currentData() is None
        )
        ordered_view = (
            in_collection
            and self.sort_combo.currentData() == "collection_order"
            and unfiltered_view
        )
        self.add_to_collection_button.setEnabled(selected)
        self.remove_from_collection_button.setEnabled(selected and in_collection)
        self.move_collection_up_button.setToolTip(
            "Clear search and other filters to reorder the complete collection."
            if in_collection and not unfiltered_view else "Move the selected movie up."
        )
        self.move_collection_down_button.setToolTip(
            "Clear search and other filters to reorder the complete collection."
            if in_collection and not unfiltered_view else "Move the selected movie down."
        )
        self.move_collection_up_button.setEnabled(ordered_view and selected and row > 0)
        self.move_collection_down_button.setEnabled(
            ordered_view and selected and row >= 0 and row < self.movies_table.rowCount() - 1
        )

    def _add_selected_to_collection(self) -> None:
        movie_id = self._selected_movie_id()
        movie = self._movies.get(movie_id) if movie_id is not None else None
        if movie is None:
            return
        collections = self.collection_service.list_collections()
        available = [
            collection for collection in collections
            if not self.collection_service.contains_movie(collection.id, movie.id)
        ]
        if not available:
            if not collections:
                QMessageBox.information(
                    self, "Create a collection",
                    "Create a movie collection before adding titles to it.",
                )
                self._manage_collections()
            else:
                self.status_label.setText("This movie is already in every collection.")
            return
        names = [item.name for item in available]
        name, accepted = QInputDialog.getItem(
            self, "Add movie to collection", "Choose a collection:", names, 0, False
        )
        if not accepted:
            return
        target = next(item for item in available if item.name == name)
        try:
            added = self.collection_service.add_movie(target.id, movie.id)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not add movie", str(exc))
            return
        self._refresh_collections()
        if added:
            self.status_label.setText(f'Added "{movie.title}" to {target.name}.')
        else:
            self.status_label.setText(f'"{movie.title}" is already in {target.name}.')
        if self.collection_combo.currentData() == target.id:
            self._refresh_movies()

    def _remove_selected_from_collection(self) -> None:
        movie_id = self._selected_movie_id()
        collection_id = self.collection_combo.currentData()
        movie = self._movies.get(movie_id) if movie_id is not None else None
        if movie is None or collection_id is None:
            return
        collection_name = self.collection_combo.currentText().rsplit(" (", 1)[0]
        if self.collection_service.remove_movie(int(collection_id), movie.id):
            self._refresh_collections(preferred_id=int(collection_id))
            self._refresh_movies()
            self.status_label.setText(f'Removed "{movie.title}" from {collection_name}.')

    def _move_selected_collection_movie(self, direction: int) -> None:
        movie_id = self._selected_movie_id()
        collection_id = self.collection_combo.currentData()
        if movie_id is None or collection_id is None:
            return
        if self.collection_service.move_movie(int(collection_id), movie_id, direction):
            self._refresh_movies()

    def _manage_collections(self) -> None:
        dialog = QDialog(self)
        dialog.setObjectName("manageMovieCollectionsDialog")
        dialog.setWindowTitle("Manage movie collections")
        dialog.resize(540, 390)
        layout = QVBoxLayout(dialog)
        collection_list = QListWidget(dialog)
        collection_list.setObjectName("managedMovieCollectionsList")
        layout.addWidget(collection_list, 1)

        actions = QHBoxLayout()
        new_button = QPushButton("New collection")
        rename_button = QPushButton("Rename / edit")
        delete_button = QPushButton("Delete")
        close_button = QPushButton("Close")
        new_button.setObjectName("newMovieCollectionButton")
        rename_button.setObjectName("renameMovieCollectionButton")
        delete_button.setObjectName("deleteMovieCollectionButton")
        actions.addWidget(new_button)
        actions.addWidget(rename_button)
        actions.addWidget(delete_button)
        actions.addStretch(1)
        actions.addWidget(close_button)
        layout.addLayout(actions)

        def refill(preferred_id: int | None = None) -> None:
            old_id = preferred_id
            if old_id is None and collection_list.currentItem() is not None:
                old_id = collection_list.currentItem().data(Qt.ItemDataRole.UserRole)
            collection_list.clear()
            sort_by = str(self.collection_sort_combo.currentData() or "name")
            for info in self.collection_service.list_collections(sort_by=sort_by):
                item = QListWidgetItem(
                    f"{info.name}  ·  {info.available_count}/{info.movie_count} available  ·  "
                    f"{info.watched_count} watched  ·  {info.completion_percent:.0f}% complete"
                )
                item.setData(Qt.ItemDataRole.UserRole, info.id)
                item.setToolTip(
                    f"{info.description or info.name}\n"
                    f"{info.in_progress_count} in progress · "
                    f"{info.not_started_count} not started · "
                    f"{info.session_count} sessions · "
                    f"{_format_runtime(info.total_watched_seconds)} recorded watch time"
                )
                collection_list.addItem(item)
                if info.id == old_id:
                    collection_list.setCurrentItem(item)
            has_selection = collection_list.currentItem() is not None
            rename_button.setEnabled(has_selection)
            delete_button.setEnabled(has_selection)

        def create_collection() -> None:
            name, accepted = QInputDialog.getText(
                dialog, "New collection", "Collection name:"
            )
            if not accepted:
                return
            description, desc_accepted = QInputDialog.getMultiLineText(
                dialog, "Collection description", "Description (optional):"
            )
            if not desc_accepted:
                return
            try:
                collection_id = self.collection_service.create_collection(name, description)
            except ValueError as exc:
                QMessageBox.warning(dialog, "Could not create collection", str(exc))
                return
            refill(collection_id)

        def rename_collection() -> None:
            current = collection_list.currentItem()
            if current is None:
                return
            collection_id = int(current.data(Qt.ItemDataRole.UserRole))
            info = next(
                (item for item in self.collection_service.list_collections() if item.id == collection_id),
                None,
            )
            if info is None:
                refill()
                return
            name, accepted = QInputDialog.getText(
                dialog, "Edit collection", "Collection name:", text=info.name
            )
            if not accepted:
                return
            description, desc_accepted = QInputDialog.getMultiLineText(
                dialog, "Edit collection description", "Description (optional):",
                info.description or "",
            )
            if not desc_accepted:
                return
            try:
                self.collection_service.update_collection(collection_id, name, description)
            except ValueError as exc:
                QMessageBox.warning(dialog, "Could not update collection", str(exc))
                return
            refill(collection_id)

        def delete_collection() -> None:
            current = collection_list.currentItem()
            if current is None:
                return
            collection_id = int(current.data(Qt.ItemDataRole.UserRole))
            info = next(
                (
                    item for item in self.collection_service.list_collections()
                    if item.id == collection_id
                ),
                None,
            )
            name = info.name if info is not None else "this collection"
            answer = QMessageBox.question(
                dialog, "Delete collection",
                f'Delete "{name}" and its movie memberships? Original movie files will not be affected.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            self.collection_service.delete_collection(collection_id)
            refill()

        new_button.clicked.connect(create_collection)
        rename_button.clicked.connect(rename_collection)
        delete_button.clicked.connect(delete_collection)
        close_button.clicked.connect(dialog.accept)
        def update_buttons() -> None:
            has_selection = collection_list.currentItem() is not None
            rename_button.setEnabled(has_selection)
            delete_button.setEnabled(has_selection)

        collection_list.currentRowChanged.connect(lambda _row: update_buttons())
        refill()
        dialog.exec()
        selected_id = self.collection_combo.currentData()
        self._refresh_collections(preferred_id=int(selected_id) if selected_id is not None else None)
        self._refresh_movies()

    def _show_movie_details(self, movie: MovieListItem | None) -> None:
        enabled = movie is not None
        for button in (
            self.play_button, self.watchlist_button, self.watched_button,
            self.rate_button,
        ):
            button.setEnabled(enabled)
        self.history_button.setEnabled(True)
        if movie is None:
            self.poster_label.setPixmap(QPixmap())
            self.poster_label.setText("🎬")
            self.detail_title.setText("Select a movie")
            self.detail_meta.setText("Your movie details will appear here.")
            self.detail_overview.setText("")
            self.play_button.setText("▶  Play movie")
            self.play_button.setToolTip("Start the selected movie from the beginning.")
            self.resume_progress_label.clear()
            self.resume_progress_label.hide()
            self.resume_progress_bar.setValue(0)
            self.resume_progress_bar.hide()
            self.watchlist_button.setText("Add to watchlist")
            self.watched_button.setText("Mark watched")
            return

        self.detail_title.setText(movie.title)
        position = max(0.0, float(movie.last_position_seconds or 0.0))
        duration = max(0.0, float(movie.runtime_seconds or 0.0))
        can_resume = position > 0 and not movie.is_watched
        if can_resume:
            self.play_button.setText("▶  Resume movie")
            self.play_button.setToolTip(f"Continue from {_format_runtime(position)}.")
            if duration > 0:
                percentage = int(min(position, duration) / duration * 100)
                remaining = max(0.0, duration - position)
                self.resume_progress_label.setText(
                    f"Resume at {_format_runtime(position)} · "
                    f"{_format_runtime(remaining)} remaining"
                )
                self.resume_progress_bar.setValue(percentage)
                self.resume_progress_bar.setFormat(f"{percentage}% watched")
                self.resume_progress_bar.show()
            else:
                self.resume_progress_label.setText(
                    f"Resume at {_format_runtime(position)} · total runtime unknown"
                )
                self.resume_progress_bar.setValue(0)
                self.resume_progress_bar.hide()
            self.resume_progress_label.show()
        else:
            self.play_button.setText(
                "▶  Play again" if movie.is_watched else "▶  Play movie"
            )
            self.play_button.setToolTip("Start the movie from the beginning.")
            self.resume_progress_label.clear()
            self.resume_progress_label.hide()
            self.resume_progress_bar.setValue(0)
            self.resume_progress_bar.hide()
        meta = [str(movie.year) if movie.year else None]
        if movie.runtime_seconds:
            meta.append(_format_runtime(movie.runtime_seconds))
        if movie.genres:
            meta.append(", ".join(movie.genres))
        if movie.user_rating is not None:
            meta.append(f"Your rating: {movie.user_rating:.1f}/10")
        if movie.watch_count:
            meta.append(f"Watch sessions: {movie.watch_count:,}")
        if movie.total_watched_seconds > 0:
            meta.append(f"Time watched: {_format_runtime(movie.total_watched_seconds)}")
        if movie.last_watched_at is not None:
            meta.append(
                f"Last watched: {movie.last_watched_at.astimezone().strftime('%Y-%m-%d')}"
            )
        self.detail_meta.setText(" · ".join(value for value in meta if value) or "Local movie")
        self.detail_overview.setText(movie.overview or "No local description available.")
        self.watchlist_button.setText("Remove from watchlist" if movie.is_watchlisted else "Add to watchlist")
        self.watched_button.setText("Mark unwatched" if movie.is_watched else "Mark watched")
        self.poster_label.setPixmap(QPixmap())
        self.poster_label.setText("🎬")
        if movie.poster_path and Path(movie.poster_path).is_file():
            pixmap = QPixmap(movie.poster_path)
            if not pixmap.isNull():
                self.poster_label.setText("")
                self.poster_label.setPixmap(pixmap.scaled(
                    self.poster_label.size(), Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ))


    def _relocate_selected_location(self) -> None:
        """Remap a moved library root without changing its source media."""
        location_id = self.location_combo.currentData()
        active_workers = (
            self._active_worker,
            self._active_audit_worker,
            
        )
        if location_id is None or any(worker is not None for worker in active_workers):
            return

        current_path = Path(self.location_combo.currentText())
        initial_directory = str(current_path.parent if current_path.parent.is_dir() else Path.home())
        title = "Select the relocated Movie Folder"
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
        self._refresh_filter_options()
        self._refresh_movies()
        self._refresh_collections()
        summary = (
            f"Updated folder path. {result.files_found:,} of {result.records_updated:,} "
            f"indexed movie(s) found; {result.files_missing:,} remain unavailable."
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

    def _choose_movie_folder(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Select a Movie Folder", str(Path.home()))
        if not directory:
            return
        try:
            location_id = self.service.add_location(Path(directory))
        except ValueError as exc:
            QMessageBox.warning(self, "Could not add movie folder", str(exc))
            return
        self._refresh_locations(preferred_id=location_id)
        self._scan_selected_location()

    def _scan_selected_location(self) -> None:
        location_id = self.location_combo.currentData()
        if (
            location_id is None
            or self._active_worker is not None
            or self._active_audit_worker is not None
        ):
            return
        self._active_worker = MovieScanWorker(self.service, int(location_id))
        self._active_worker.signals.progress.connect(self._on_scan_progress)
        self._active_worker.signals.finished.connect(self._on_scan_finished)
        self._active_worker.signals.failed.connect(self._on_scan_failed)
        self._set_scan_controls(False)
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setFormat("Scanning movie folder…")
        self.scan_progress.show()
        self.status_label.setText("Discovering local video files and reading sidecar metadata…")
        self.status_message.emit("Movie scan started.")
        self.thread_pool.start(self._active_worker)

    def _on_scan_progress(self, progress: MovieScanProgress) -> None:
        self.scan_progress.setRange(0, max(progress.total, 1))
        self.scan_progress.setValue(progress.current)
        self.scan_progress.setFormat(f"Scanning {progress.current:,} of {progress.total:,}")

    def _on_scan_finished(self, result: MovieScanResult) -> None:
        self._active_worker = None
        self._set_scan_controls(True)
        self.scan_progress.hide()
        self._refresh_filter_options()
        self._refresh_movies()
        summary = (
            f"Movie scan complete: {result.files_added:,} added, "
            f"{result.files_updated:,} updated, {result.files_unchanged:,} unchanged, "
            f"{result.files_failed:,} failed."
        )
        self.status_label.setText(summary)
        self.status_message.emit(summary)
        if result.errors:
            QMessageBox.warning(
                self, "Movie scan completed with warnings",
                "Some movie files could not be indexed. The rest were scanned.\n\n"
                + "\n".join(result.errors[:8]),
            )

    def _on_scan_failed(self, message: str) -> None:
        self._active_worker = None
        self._set_scan_controls(True)
        self.scan_progress.hide()
        self.status_label.setText("The movie scan could not be completed.")
        self.status_message.emit("Movie scan failed.")
        QMessageBox.critical(self, "Movie scan failed", message)
        logger.error("Movie library scan failed: %s", message)

    def _audit_library(self) -> None:
        """Run a read-only audit without competing with an active scan."""

        if self._active_worker is not None or self._active_audit_worker is not None:
            return

        self._active_audit_worker = MovieLibraryAuditWorker(self.database)
        self._active_audit_worker.signals.progress.connect(
            self._on_library_audit_progress
        )
        self._active_audit_worker.signals.finished.connect(
            self._on_library_audit_finished
        )
        self._active_audit_worker.signals.failed.connect(
            self._on_library_audit_failed
        )
        self._set_scan_controls(False)
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setFormat("Auditing Cinema library without changing files…")
        self.scan_progress.show()
        self.status_label.setText(
            "Checking local movie files, metadata and poster references…"
        )
        self.status_message.emit("Cinema library audit started.")
        self.thread_pool.start(self._active_audit_worker)

    def _on_library_audit_progress(
        self, progress: MovieLibraryAuditProgress
    ) -> None:
        self.scan_progress.setRange(0, max(progress.total, 1))
        self.scan_progress.setValue(progress.completed)
        self.scan_progress.setFormat(
            f"Auditing library {progress.completed:,} of {progress.total:,}"
        )
        self.status_label.setText(f"Checking: {Path(progress.path).name}")

    def _on_library_audit_finished(self, report) -> None:
        self._active_audit_worker = None
        self._set_scan_controls(True)
        self.scan_progress.hide()
        summary = (
            f"Cinema audit complete: {report.total_movies:,} movies inspected, "
            f"{report.issue_count:,} findings."
        )
        self.status_label.setText(summary)
        self.status_message.emit(summary)
        dialog = MovieLibraryAuditDialog(report, self)
        dialog.exec()

    def _on_library_audit_failed(self, message: str) -> None:
        self._active_audit_worker = None
        self._set_scan_controls(True)
        self.scan_progress.hide()
        self.status_label.setText("The Cinema library audit could not be completed.")
        self.status_message.emit("Cinema library audit failed.")
        QMessageBox.warning(self, "Cinema library audit failed", message)
        logger.error("Cinema library audit failed: %s", message)

    def _set_scan_controls(self, enabled: bool) -> None:
        self.scan_button.setEnabled(enabled and self.location_combo.currentData() is not None)
        self.audit_button.setEnabled(enabled)
        self.add_folder_button.setEnabled(enabled)
        self.refresh_button.setEnabled(enabled)
        self.relocate_folder_button.setEnabled(
            enabled and self.location_combo.currentData() is not None
        )

    def _play_selected(self) -> None:
        movie_id = self._selected_movie_id()
        movie = self._movies.get(movie_id) if movie_id is not None else None
        if movie is None:
            return
        if self._player_dialog is not None and self._player_dialog.isVisible():
            self._player_dialog.raise_()
            self._player_dialog.activateWindow()
            return
        dialog = MoviePlayerDialog(self.database, movie, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dialog.playback_started.connect(self._pause_music_for_movie)
        dialog.controller.playback_state_changed.connect(self.audio_state_changed)
        dialog.finished.connect(self._on_player_closed)
        self._player_dialog = dialog
        dialog.show()

    def _pause_music_for_movie(self) -> None:
        # The persistent music player is paused whenever cinema audio starts.
        self.playback_started.emit()

    def _on_player_closed(self, _result: int = 0) -> None:
        self._player_dialog = None
        self.audio_state_changed.emit("stopped")
        self._refresh_movies()

    def _toggle_watchlist(self) -> None:
        movie_id = self._selected_movie_id()
        movie = self._movies.get(movie_id) if movie_id is not None else None
        if movie is None:
            return
        self.service.set_watchlisted(movie.id, not movie.is_watchlisted)
        self._refresh_movies()

    def _toggle_watched(self) -> None:
        movie_id = self._selected_movie_id()
        movie = self._movies.get(movie_id) if movie_id is not None else None
        if movie is None:
            return
        self.service.mark_watched(movie.id, not movie.is_watched)
        self._refresh_movies()

    def _rate_selected(self) -> None:
        movie_id = self._selected_movie_id()
        movie = self._movies.get(movie_id) if movie_id is not None else None
        if movie is None:
            return
        rating, accepted = QInputDialog.getDouble(
            self, "Rate movie", "Your rating (0–10):",
            movie.user_rating if movie.user_rating is not None else 8.0,
            0.0, 10.0, 1,
        )
        if accepted:
            self.service.set_rating(movie.id, rating)
            self._refresh_movies()

    def _show_recommendations(self) -> None:
        location_id = self.location_combo.currentData()
        recommendations = self.recommendation_service.recommend(
            location_id=int(location_id) if location_id is not None else None,
            limit=12,
        )
        dialog = QDialog(self)
        dialog.setObjectName("movieRecommendationsDialog")
        dialog.setWindowTitle("Recommended for you")
        dialog.resize(600, 440)
        layout = QVBoxLayout(dialog)
        introduction = QLabel(
            "Suggestions are ranked from your local ratings, genres and viewing history. "
            "No online recommendation service is used."
        )
        introduction.setWordWrap(True)
        layout.addWidget(introduction)

        recommendation_list = QListWidget(dialog)
        recommendation_list.setObjectName("movieRecommendationsList")
        for recommendation in recommendations:
            year = f" ({recommendation.year})" if recommendation.year else ""
            genres = ", ".join(recommendation.genres) or "Genres unavailable"
            item = QListWidgetItem(
                f"{recommendation.title}{year}\n{recommendation.reason}\n{genres}"
            )
            item.setData(Qt.ItemDataRole.UserRole, recommendation.movie_id)
            item.setToolTip(f"Personalized match: {recommendation.score:.0%}")
            recommendation_list.addItem(item)
        layout.addWidget(recommendation_list, 1)

        empty_label = QLabel(
            "No suggestions yet. Rate a few movies, watch titles from different genres, "
            "or add movies to your watchlist to build a local recommendation profile."
        )
        empty_label.setObjectName("movieRecommendationsEmptyLabel")
        empty_label.setWordWrap(True)
        empty_label.setVisible(not recommendations)
        recommendation_list.setVisible(bool(recommendations))
        layout.addWidget(empty_label)

        actions = QHBoxLayout()
        actions.addStretch(1)
        view_button = QPushButton("View in library")
        view_button.setObjectName("viewRecommendationButton")
        view_button.setEnabled(False)
        close_button = QPushButton("Close")
        close_button.clicked.connect(dialog.accept)
        actions.addWidget(view_button)
        actions.addWidget(close_button)
        layout.addLayout(actions)

        recommendation_list.currentRowChanged.connect(
            lambda row: view_button.setEnabled(row >= 0)
        )

        def open_selected_recommendation() -> None:
            item = recommendation_list.currentItem()
            if item is None:
                return
            movie_id = item.data(Qt.ItemDataRole.UserRole)
            if movie_id is None:
                return
            dialog.accept()
            self._show_recommended_movie(int(movie_id))

        view_button.clicked.connect(open_selected_recommendation)
        recommendation_list.itemDoubleClicked.connect(
            lambda _item: open_selected_recommendation()
        )
        dialog.exec()

    def _show_recommended_movie(self, movie_id: int) -> None:
        """Clear browse filters and focus the selected recommendation."""

        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)
        for combo, value in (
            (self.filter_combo, "all"),
            (self.genre_combo, None),
            (self.year_combo, None),
            (self.sort_combo, "title"),
            (self.collection_combo, None),
        ):
            combo.blockSignals(True)
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)
            combo.blockSignals(False)

        self._refresh_movies()
        self._select_movie_id(movie_id)
        self._selection_changed()
        item = self.movies_table.item(self.movies_table.currentRow(), 0)
        movie = self._movies.get(movie_id)
        if item is not None and movie is not None:
            self.movies_table.scrollToItem(item)
            self.status_label.setText(f"Recommendation selected: {movie.title}")

    def _show_watch_history(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Movie watch history")
        dialog.resize(720, 420)
        layout = QVBoxLayout(dialog)
        table = QTableWidget(0, 5, dialog)
        table.setHorizontalHeaderLabels(["Movie", "Started", "Watched", "Status", "Session"])
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        for row, item in enumerate(self.watch_service.list_history(100)):
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(item.title))
            table.setItem(row, 1, QTableWidgetItem(item.started_at.astimezone().strftime("%Y-%m-%d %H:%M")))
            table.setItem(row, 2, QTableWidgetItem(_format_runtime(item.watched_seconds)))
            table.setItem(row, 3, QTableWidgetItem("Completed" if item.completed else "In progress / stopped"))
            table.setItem(row, 4, QTableWidgetItem(str(item.session_id)))
        layout.addWidget(table)
        close_button = QPushButton("Close")
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(close_button)
        dialog.exec()

    def pause_active_movie(self) -> None:
        if self._player_dialog is not None and self._player_dialog.isVisible():
            self._player_dialog.controller.pause()

    def shutdown(self) -> None:
        self.thread_pool.waitForDone()
        self._active_worker = None
        self._active_audit_worker = None
        if self._player_dialog is not None:
            self._player_dialog.close()
            self._player_dialog = None


def _movie_progress_text(movie: MovieListItem) -> str:
    """Describe a movie playhead without guessing when its runtime is unknown."""

    if movie.is_watched:
        return "Watched"
    position = max(0.0, float(movie.last_position_seconds or 0.0))
    duration = max(0.0, float(movie.runtime_seconds or 0.0))
    if position <= 0:
        return "Not started"
    if duration > 0:
        percentage = int(min(position, duration) / duration * 100)
        return (
            f"{percentage}% · {_format_runtime(position)} / "
            f"{_format_runtime(duration)}"
        )
    return f"Resume at {_format_runtime(position)}"


def _movie_progress_tooltip(movie: MovieListItem) -> str:
    if movie.is_watched:
        return "This movie is marked as watched."
    position = max(0.0, float(movie.last_position_seconds or 0.0))
    duration = max(0.0, float(movie.runtime_seconds or 0.0))
    if position <= 0:
        return "This movie has not been started."
    if duration > 0:
        percentage = int(min(position, duration) / duration * 100)
        remaining = max(0.0, duration - position)
        return (
            f"{percentage}% watched. Resume at {_format_runtime(position)}; "
            f"{_format_runtime(remaining)} remaining."
        )
    return f"Resume at {_format_runtime(position)}. Total runtime is unknown."


def _format_runtime(seconds: float | None) -> str:
    if seconds is None or seconds <= 0:
        return "—"
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"
