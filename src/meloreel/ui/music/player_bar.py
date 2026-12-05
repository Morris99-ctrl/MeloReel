"""Persistent Spotify-inspired bottom playback controls."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from meloreel.music.playback import PlaybackController


class PlaybackBar(QFrame):
    """A compact player that remains visible while navigating MeloReel."""

    def __init__(self, controller: PlaybackController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("playbackBar")
        self.setMinimumHeight(94)
        self._build_interface()
        self._connect_signals()
        self._apply_styles()

    def _build_interface(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(20, 10, 20, 10)
        root.setSpacing(18)

        track_area = QHBoxLayout()
        track_area.setSpacing(10)
        self.artwork_label = QLabel()
        self.artwork_label.setObjectName("playerArtwork")
        self.artwork_label.setFixedSize(52, 52)
        self.artwork_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.artwork_label.setText("♫")
        track_text = QVBoxLayout()
        track_text.setSpacing(3)
        self.track_title_label = QLabel("Nothing playing")
        self.track_title_label.setObjectName("playerTrackTitle")
        self.track_title_label.setMaximumWidth(220)
        self.track_title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.track_artist_label = QLabel("Choose a song from your library")
        self.track_artist_label.setObjectName("playerTrackArtist")
        self.track_artist_label.setMaximumWidth(220)
        track_text.addWidget(self.track_title_label)
        track_text.addWidget(self.track_artist_label)
        track_area.addWidget(self.artwork_label)
        track_area.addLayout(track_text)
        track_container = QWidget()
        track_container.setLayout(track_area)
        track_container.setMinimumWidth(260)
        root.addWidget(track_container, 1)

        center = QVBoxLayout()
        center.setSpacing(5)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.shuffle_button = QPushButton("Shuffle")
        self.shuffle_button.setObjectName("shuffleButton")
        self.shuffle_button.setCheckable(True)
        self.previous_button = QPushButton("|◀")
        self.previous_button.setObjectName("previousButton")
        self.play_pause_button = QPushButton("▶")
        self.play_pause_button.setObjectName("playPauseButton")
        self.play_pause_button.setFixedSize(38, 34)
        self.next_button = QPushButton("▶|")
        self.next_button.setObjectName("nextButton")
        self.repeat_button = QPushButton("Repeat off")
        self.repeat_button.setObjectName("repeatButton")
        self.queue_button = QPushButton("Queue")
        self.queue_button.setObjectName("queueButton")
        controls.addStretch(1)
        for button in (
            self.shuffle_button, self.previous_button, self.play_pause_button,
            self.next_button, self.repeat_button, self.queue_button,
        ):
            controls.addWidget(button)
        controls.addStretch(1)

        seek_row = QHBoxLayout()
        seek_row.setSpacing(8)
        self.position_label = QLabel("0:00")
        self.position_label.setObjectName("playerTimeLabel")
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setObjectName("playerPositionSlider")
        self.position_slider.setRange(0, 0)
        self.position_slider.setEnabled(False)
        self.duration_label = QLabel("0:00")
        self.duration_label.setObjectName("playerTimeLabel")
        self.position_label.setMinimumWidth(38)
        self.duration_label.setMinimumWidth(38)
        seek_row.addWidget(self.position_label)
        seek_row.addWidget(self.position_slider, 1)
        seek_row.addWidget(self.duration_label)
        center.addLayout(controls)
        center.addLayout(seek_row)
        center_container = QWidget()
        center_container.setLayout(center)
        root.addWidget(center_container, 3)

        volume_area = QHBoxLayout()
        volume_area.setSpacing(8)
        volume_icon = QLabel("VOL")
        volume_icon.setObjectName("playerVolumeLabel")
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setObjectName("playerVolumeSlider")
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(self.controller.volume_percent)
        self.volume_slider.setFixedWidth(110)
        volume_area.addWidget(volume_icon)
        volume_area.addWidget(self.volume_slider)
        volume_container = QWidget()
        volume_container.setLayout(volume_area)
        root.addWidget(volume_container)

    def _connect_signals(self) -> None:
        self.play_pause_button.clicked.connect(self.controller.toggle_play_pause)
        self.previous_button.clicked.connect(self.controller.previous_track)
        self.next_button.clicked.connect(self.controller.next_track)
        self.shuffle_button.toggled.connect(self.controller.set_shuffle)
        self.repeat_button.clicked.connect(self._cycle_repeat)
        self.queue_button.clicked.connect(self._show_queue)
        self.position_slider.sliderReleased.connect(
            lambda: self.controller.seek(self.position_slider.value())
        )
        self.volume_slider.valueChanged.connect(self.controller.set_volume)

        self.controller.track_changed.connect(self._on_track_changed)
        self.controller.playback_state_changed.connect(self._on_playback_state_changed)
        self.controller.position_changed.connect(self._on_position_changed)
        self.controller.duration_changed.connect(self._on_duration_changed)
        self.controller.shuffle_changed.connect(self._on_shuffle_changed)
        self.controller.repeat_changed.connect(self._on_repeat_changed)
        self.controller.volume_changed.connect(self.volume_slider.setValue)
        self.controller.error_occurred.connect(self._on_playback_error)

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QFrame#playbackBar { background: #171C24; border-top: 1px solid #303947; }
            QLabel#playerArtwork { background: #242D38; color: #63D6B0; border-radius: 7px; font-size: 23px; }
            QLabel#playerTrackTitle { color: #F4F6F8; font-size: 12px; font-weight: 600; }
            QLabel#playerTrackArtist, QLabel#playerTimeLabel, QLabel#playerVolumeLabel {
                color: #95A0AF; font-size: 10px;
            }
            QPushButton { color: #B9C2CE; background: transparent; border: none; padding: 5px 7px; }
            QPushButton:hover { color: #FFFFFF; background: #28323E; border-radius: 6px; }
            QPushButton:checked { color: #63D6B0; }
            QPushButton#playPauseButton { background: #63D6B0; color: #101318; border-radius: 17px; font-weight: 700; }
            QPushButton#playPauseButton:hover { background: #83E6C4; }
            QSlider::groove:horizontal { height: 4px; background: #3A4553; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: #63D6B0; border-radius: 2px; }
            QSlider::handle:horizontal { background: #E8F3EF; width: 10px; margin: -4px 0; border-radius: 5px; }
            """
        )

    def _on_track_changed(self, track: object) -> None:
        if track is None:
            self.track_title_label.setText("Nothing playing")
            self.track_artist_label.setText("Choose a song from your library")
            self.artwork_label.setPixmap(QPixmap())
            self.artwork_label.setText("♫")
            self.position_slider.setRange(0, 0)
            self.position_slider.setEnabled(False)
            self.duration_label.setText("0:00")
            return
        self.track_title_label.setText(str(getattr(track, "title", "Unknown title")))
        self.track_artist_label.setText(str(getattr(track, "artist", "Unknown Artist")))
        self.track_title_label.setToolTip(str(getattr(track, "path", "")))
        artwork_path = getattr(track, "artwork_path", None)
        pixmap = QPixmap(str(artwork_path)) if artwork_path and Path(artwork_path).is_file() else QPixmap()
        if pixmap.isNull():
            self.artwork_label.setPixmap(QPixmap())
            self.artwork_label.setText("♫")
        else:
            self.artwork_label.setText("")
            self.artwork_label.setPixmap(
                pixmap.scaled(52, 52, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                              Qt.TransformationMode.SmoothTransformation)
            )

    def _on_playback_state_changed(self, state: str) -> None:
        self.play_pause_button.setText("Ⅱ" if state == "playing" else "▶")
        self.play_pause_button.setToolTip("Pause" if state == "playing" else "Play")

    def _on_position_changed(self, position_ms: int) -> None:
        if not self.position_slider.isSliderDown():
            self.position_slider.setValue(position_ms)
        self.position_label.setText(_format_time(position_ms))

    def _on_duration_changed(self, duration_ms: int) -> None:
        self.position_slider.setRange(0, max(0, duration_ms))
        self.position_slider.setEnabled(duration_ms > 0)
        self.duration_label.setText(_format_time(duration_ms))

    def _on_shuffle_changed(self, enabled: bool) -> None:
        self.shuffle_button.setChecked(enabled)

    def _cycle_repeat(self) -> None:
        self.controller.cycle_repeat_mode()

    def _on_repeat_changed(self, mode: str) -> None:
        labels = {"off": "Repeat off", "all": "Repeat all", "one": "Repeat one"}
        self.repeat_button.setText(labels.get(mode, "Repeat off"))
        self.repeat_button.setToolTip(f"Repeat mode: {mode}")
        self.repeat_button.setStyleSheet("color: #63D6B0;" if mode != "off" else "")

    def _show_queue(self) -> None:
        tracks = list(self.controller.queue.ordered_tracks)
        if not tracks:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Playback queue")
        dialog.setMinimumSize(460, 420)
        layout = QVBoxLayout(dialog)
        heading = QLabel("UP NEXT")
        heading.setStyleSheet("color: #8D98A8; font-size: 10px; font-weight: 700;")
        queue_list = QListWidget()
        current_index = self.controller.queue.current_order_position
        for index, track in enumerate(tracks):
            prefix = "▶  " if index == current_index else "   "
            queue_list.addItem(f"{prefix}{track.title}  ·  {track.artist}")
        if current_index is not None:
            queue_list.setCurrentRow(current_index)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        play_selected = QPushButton("Play selected")
        buttons.addButton(play_selected, QDialogButtonBox.ButtonRole.ActionRole)
        play_selected.clicked.connect(
            lambda: self._play_queue_row(dialog, queue_list.currentRow(), tracks)
        )
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(heading)
        layout.addWidget(queue_list, 1)
        layout.addWidget(buttons)
        dialog.exec()

    def _play_queue_row(self, dialog: QDialog, row: int, tracks: list) -> None:
        if 0 <= row < len(tracks):
            self.controller.play_queue(tracks, row)
            dialog.accept()

    def _on_playback_error(self, message: str) -> None:
        self.track_artist_label.setToolTip(message)
        self.track_artist_label.setText("Playback unavailable")


def _format_time(milliseconds: int) -> str:
    seconds = max(0, int(milliseconds // 1000))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
