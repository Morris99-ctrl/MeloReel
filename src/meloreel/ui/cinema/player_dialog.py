"""Video player window with resume support and embedded/external SRT subtitles."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtMultimediaWidgets import QVideoWidget

from meloreel.cinema.library import MovieListItem
from meloreel.cinema.playback import MoviePlaybackController
from meloreel.cinema.subtitles import SubtitleCue, active_subtitle_text, parse_srt
from meloreel.cinema.watch_tracker import MovieWatchTracker
from meloreel.database.connection import Database

logger = logging.getLogger("meloreel.ui.cinema.player")


class MoviePlayerDialog(QDialog):
    """A separate movie player so video playback does not disrupt the music UI."""

    playback_started = Signal()
    playback_stopped = Signal()

    def __init__(
        self,
        database: Database,
        movie: MovieListItem,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.database = database
        self.movie = movie
        self.controller = MoviePlaybackController(self)
        self.watch_tracker = MovieWatchTracker(database, self.controller, movie.id, self)
        self._subtitle_cues: tuple[SubtitleCue, ...] = ()
        self._subtitle_path: Path | None = None
        self._extra_subtitle_paths: list[Path] = []

        self.setWindowTitle(f"Playing · {movie.title}")
        self.setMinimumSize(760, 520)
        self.resize(1120, 720)
        self._build_interface()
        self._connect_signals()
        self.controller.set_video_output(self.video_widget)
        self.controller.load(movie, resume_position_seconds=movie.last_position_seconds)
        self._load_matching_sidecar_subtitles()

    def _build_interface(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel(self.movie.title)
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #F4F6F8;")
        year = QLabel(str(self.movie.year) if self.movie.year else "Local movie")
        year.setStyleSheet("color: #9AA5B3;")
        header.addWidget(title)
        header.addWidget(year)
        header.addStretch(1)
        self.fullscreen_button = QPushButton("Full screen")
        self.fullscreen_button.clicked.connect(self._toggle_fullscreen)
        header.addWidget(self.fullscreen_button)
        root.addLayout(header)

        self.video_container = QWidget(self)
        self.video_container.setMinimumHeight(340)
        self.video_container.setStyleSheet("background: #050608; border-radius: 8px;")
        stack = QStackedLayout(self.video_container)
        stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self.video_widget = QVideoWidget(self.video_container)
        self.video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.subtitle_overlay = QLabel(self.video_container)
        self.subtitle_overlay.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
        self.subtitle_overlay.setWordWrap(True)
        self.subtitle_overlay.setTextFormat(Qt.TextFormat.RichText)
        self.subtitle_overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.subtitle_overlay.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
        self.subtitle_overlay.setContentsMargins(36, 20, 36, 36)
        self.subtitle_overlay.setStyleSheet("background: transparent; color: white; font-size: 19px;")
        self.subtitle_overlay.hide()
        stack.addWidget(self.video_widget)
        stack.addWidget(self.subtitle_overlay)
        root.addWidget(self.video_container, 1)

        control_frame = QFrame(self)
        control_frame.setStyleSheet(
            "QFrame { background: #191F28; border: 1px solid #2A3340; border-radius: 10px; }"
            "QPushButton, QComboBox { background: #252D38; color: #E9EDF2; border: 1px solid #384353; padding: 7px 10px; border-radius: 6px; }"
            "QLabel { color: #AEB7C4; }"
            "QSlider::groove:horizontal { height: 5px; background: #394352; border-radius: 2px; }"
            "QSlider::handle:horizontal { background: #63D6B0; width: 13px; margin: -5px 0; border-radius: 6px; }"
        )
        controls = QVBoxLayout(control_frame)
        controls.setContentsMargins(14, 12, 14, 12)
        seek_row = QHBoxLayout()
        self.position_label = QLabel("0:00")
        self.position_label.setMinimumWidth(48)
        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 0)
        self.duration_label = QLabel("0:00")
        self.duration_label.setMinimumWidth(48)
        seek_row.addWidget(self.position_label)
        seek_row.addWidget(self.seek_slider, 1)
        seek_row.addWidget(self.duration_label)
        controls.addLayout(seek_row)

        action_row = QHBoxLayout()
        self.play_pause_button = QPushButton("Play")
        self.play_pause_button.clicked.connect(self.controller.toggle_play_pause)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.controller.stop)
        self.subtitle_combo = QComboBox()
        self.subtitle_combo.setMinimumWidth(210)
        self.subtitle_combo.addItem("Subtitles off", ("off", -1))
        self.subtitle_combo.currentIndexChanged.connect(self._subtitle_selection_changed)
        self.load_subtitle_button = QPushButton("Load SRT…")
        self.load_subtitle_button.clicked.connect(self._choose_subtitle_file)
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.setMaximumWidth(120)
        self.volume_slider.valueChanged.connect(self.controller.set_volume)
        action_row.addWidget(self.play_pause_button)
        action_row.addWidget(self.stop_button)
        action_row.addSpacing(12)
        action_row.addWidget(QLabel("Subtitles"))
        action_row.addWidget(self.subtitle_combo)
        action_row.addWidget(self.load_subtitle_button)
        action_row.addStretch(1)
        action_row.addWidget(QLabel("Volume"))
        action_row.addWidget(self.volume_slider)
        controls.addLayout(action_row)
        root.addWidget(control_frame)

        self.status_label = QLabel("Loading movie…")
        self.status_label.setStyleSheet("color: #8D98A8; font-size: 11px;")
        root.addWidget(self.status_label)

        self._position_timer = QTimer(self)
        self._position_timer.setInterval(250)
        self._position_timer.timeout.connect(self._refresh_position_and_subtitles)
        self._position_timer.start()

    def _connect_signals(self) -> None:
        self.controller.position_changed.connect(self._on_position_changed)
        self.controller.duration_changed.connect(self._on_duration_changed)
        self.controller.playback_state_changed.connect(self._on_playback_state_changed)
        self.controller.subtitle_tracks_changed.connect(self._populate_subtitle_tracks)
        self.controller.media_loaded.connect(self._on_media_loaded)
        self.controller.error_occurred.connect(self._on_playback_error)
        self.seek_slider.sliderReleased.connect(self._seek_to_slider)

    def _on_media_loaded(self) -> None:
        if not self.controller.player.hasVideo():
            self.status_label.setText("This file loaded, but no video stream was detected.")
        else:
            self.status_label.setText("Playing locally · progress is saved automatically")
        self._populate_subtitle_tracks(self.controller.subtitle_tracks)

    def _on_playback_state_changed(self, state: str) -> None:
        self.play_pause_button.setText("Pause" if state == "playing" else "Play")
        if state == "playing":
            self.playback_started.emit()
        else:
            self.playback_stopped.emit()

    def _on_position_changed(self, position_ms: int) -> None:
        self.position_label.setText(_format_time(position_ms))
        self._refresh_external_subtitle(int(position_ms))

    def _on_duration_changed(self, duration_ms: int) -> None:
        self.seek_slider.setRange(0, max(0, int(duration_ms)))
        self.duration_label.setText(_format_time(duration_ms))

    def _refresh_position_and_subtitles(self) -> None:
        position = self.controller.position_ms
        if not self.seek_slider.isSliderDown():
            self.seek_slider.setValue(position)
        self.position_label.setText(_format_time(position))
        self._refresh_external_subtitle(position)

    def _seek_to_slider(self) -> None:
        self.controller.seek(self.seek_slider.value())

    def _populate_subtitle_tracks(self, tracks: object) -> None:
        current = self.subtitle_combo.currentData()
        self.subtitle_combo.blockSignals(True)
        self.subtitle_combo.clear()
        self.subtitle_combo.addItem("Subtitles off", ("off", -1))
        for index, _track in enumerate(list(tracks or [])):
            self.subtitle_combo.addItem(f"Embedded subtitle {index + 1}", ("embedded", index))
        external_paths = list(self._matching_subtitle_paths())
        external_paths.extend(path for path in self._extra_subtitle_paths if path not in external_paths)
        for path in external_paths:
            self.subtitle_combo.addItem(path.name, ("external", str(path)))
        # Retain a selected option after tracks refresh if it still exists.
        if current is not None:
            found = self.subtitle_combo.findData(current)
            if found >= 0:
                self.subtitle_combo.setCurrentIndex(found)
        self.subtitle_combo.blockSignals(False)

    def _subtitle_selection_changed(self, _index: int) -> None:
        data = self.subtitle_combo.currentData()
        if not data:
            return
        kind, value = data
        if kind == "embedded":
            self._subtitle_cues = ()
            self._subtitle_path = None
            self.subtitle_overlay.clear()
            self.subtitle_overlay.hide()
            try:
                self.controller.set_embedded_subtitle(int(value))
                self.status_label.setText("Using embedded subtitles")
            except ValueError as exc:
                self.status_label.setText(str(exc))
        elif kind == "external":
            self.controller.set_embedded_subtitle(-1)
            self._load_external_subtitle(Path(str(value)))
        else:
            self.controller.set_embedded_subtitle(-1)
            self._subtitle_cues = ()
            self._subtitle_path = None
            self.subtitle_overlay.clear()
            self.subtitle_overlay.hide()

    def _load_matching_sidecar_subtitles(self) -> None:
        paths = self._matching_subtitle_paths()
        if paths:
            self._populate_subtitle_tracks(self.controller.subtitle_tracks)

    def _matching_subtitle_paths(self) -> list[Path]:
        movie_path = Path(self.movie.path)
        candidates = [movie_path.with_suffix(".srt")]
        candidates.extend(sorted(movie_path.parent.glob(f"{movie_path.stem}.*.srt")))
        result: list[Path] = []
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
                if resolved.is_file() and resolved not in result:
                    result.append(resolved)
            except OSError:
                continue
        return result

    def _choose_subtitle_file(self) -> None:
        selected, _ = QFileDialog.getOpenFileName(
            self, "Select an SRT subtitle file", str(Path(self.movie.path).parent),
            "SubRip subtitles (*.srt)",
        )
        if selected:
            self._load_external_subtitle(Path(selected))
            self._populate_subtitle_tracks(self.controller.subtitle_tracks)
            data = ("external", str(Path(selected).resolve()))
            index = self.subtitle_combo.findData(data)
            if index >= 0:
                self.subtitle_combo.setCurrentIndex(index)

    def _load_external_subtitle(self, path: Path) -> None:
        try:
            self._subtitle_cues = parse_srt(path)
            self._subtitle_path = path.resolve()
            if self._subtitle_path not in self._extra_subtitle_paths:
                self._extra_subtitle_paths.append(self._subtitle_path)
            self.status_label.setText(f"External subtitles · {path.name}")
            self._refresh_external_subtitle(self.controller.position_ms)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not load subtitles", str(exc))

    def _refresh_external_subtitle(self, position_ms: int) -> None:
        if not self._subtitle_cues:
            return
        cue = active_subtitle_text(self._subtitle_cues, position_ms)
        if cue:
            self.subtitle_overlay.setText(
                '<div align="center"><span style="background-color:rgba(0,0,0,190);'
                'color:white; padding:7px 11px;">' + cue + "</span></div>"
            )
            self.subtitle_overlay.show()
            self.subtitle_overlay.raise_()
        else:
            self.subtitle_overlay.clear()
            self.subtitle_overlay.hide()

    def _on_playback_error(self, message: str) -> None:
        self.status_label.setText(f"Playback error: {message}")
        logger.error("Unable to play movie %s: %s", self.movie.path, message)

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.fullscreen_button.setText("Full screen")
        else:
            self.showFullScreen()
            self.fullscreen_button.setText("Exit full screen")

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt virtual method name
        self._position_timer.stop()
        self.watch_tracker.shutdown()
        self.controller.shutdown()
        super().closeEvent(event)


def _format_time(milliseconds: int) -> str:
    seconds = max(0, int(milliseconds) // 1000)
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
