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
    QMenu,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from meloreel.music.playback import PlaybackController


class PlaybackQueueDialog(QDialog):
    """Inspect and edit the active playback order without interrupting playback."""

    def __init__(
        self,
        controller: PlaybackController,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("playbackQueueDialog")
        self.setWindowTitle("Playback queue")
        self.setMinimumSize(520, 470)
        layout = QVBoxLayout(self)
        heading = QLabel("UP NEXT")
        heading.setStyleSheet("color: #8D98A8; font-size: 10px; font-weight: 700;")
        self.queue_list = QListWidget()
        self.queue_list.setObjectName("playbackQueueList")
        self.queue_list.currentRowChanged.connect(self._update_action_state)
        self.queue_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.queue_list.customContextMenuRequested.connect(
            self._show_queue_context_menu
        )

        reorder_actions = QHBoxLayout()
        self.move_up_button = QPushButton("Move Up")
        self.move_up_button.setObjectName("moveQueueItemUpButton")
        self.move_up_button.clicked.connect(lambda: self._move_selected(-1))
        self.move_down_button = QPushButton("Move Down")
        self.move_down_button.setObjectName("moveQueueItemDownButton")
        self.move_down_button.clicked.connect(lambda: self._move_selected(1))
        self.remove_button = QPushButton("Remove Selected")
        self.remove_button.setObjectName("removeQueueItemButton")
        self.remove_button.clicked.connect(self._remove_selected)
        for button in (
            self.move_up_button,
            self.move_down_button,
            self.remove_button,
        ):
            reorder_actions.addWidget(button)

        actions = QHBoxLayout()
        self.clear_button = QPushButton("Clear Queue")
        self.clear_button.setObjectName("clearPlaybackQueueButton")
        self.clear_button.clicked.connect(self.controller.clear_queue)
        self.play_selected_button = QPushButton("Play Selected")
        self.play_selected_button.setObjectName("playSelectedQueueItemButton")
        self.play_selected_button.clicked.connect(self._play_selected)
        close_button = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button.rejected.connect(self.reject)
        actions.addWidget(self.clear_button)
        actions.addStretch(1)
        actions.addWidget(self.play_selected_button)
        actions.addWidget(close_button)

        layout.addWidget(heading)
        layout.addWidget(self.queue_list, 1)
        layout.addLayout(reorder_actions)
        layout.addLayout(actions)
        self.controller.queue_changed.connect(self._refresh_queue)
        self.finished.connect(self._disconnect_queue_signal)
        self._refresh_queue()

    def _refresh_queue(self, *_args) -> None:
        """Refresh queue rows and keep the current track visibly marked."""

        tracks = list(self.controller.queue.ordered_tracks)
        current_position = self.controller.queue.current_order_position
        self.queue_list.blockSignals(True)
        self.queue_list.clear()
        for index, track in enumerate(tracks):
            prefix = "▶  " if index == current_position else "   "
            self.queue_list.addItem(f"{prefix}{track.title}  ·  {track.artist}")
        if tracks:
            selected_row = (
                current_position
                if 0 <= current_position < len(tracks)
                else min(max(self.queue_list.currentRow(), 0), len(tracks) - 1)
            )
            self.queue_list.setCurrentRow(selected_row)
        self.queue_list.blockSignals(False)
        self._update_action_state()

    def _update_action_state(self, *_args) -> None:
        row = self.queue_list.currentRow()
        count = self.queue_list.count()
        self.move_up_button.setEnabled(0 < row < count)
        self.move_down_button.setEnabled(0 <= row < count - 1)
        self.remove_button.setEnabled(0 <= row < count)
        self.play_selected_button.setEnabled(0 <= row < count)
        self.clear_button.setEnabled(count > 0)

    def _move_selected(self, offset: int) -> None:
        row = self.queue_list.currentRow()
        target = row + offset
        if 0 <= row < self.queue_list.count() and 0 <= target < self.queue_list.count():
            self.controller.move_queue_item(row, target)
            self.queue_list.setCurrentRow(target)

    def _remove_selected(self) -> None:
        row = self.queue_list.currentRow()
        if 0 <= row < self.queue_list.count():
            self.controller.remove_queue_item(row)

    def _play_selected(self) -> None:
        self._play_queue_row(self.queue_list.currentRow())

    def _play_queue_row(self, row: int) -> None:
        tracks = list(self.controller.queue.ordered_tracks)
        if 0 <= row < len(tracks):
            self.controller.play_queue(tracks, row, preserve_order=True)
            self.accept()

    def _move_queue_row_next(self, row: int) -> None:
        current_position = self.controller.queue.current_order_position
        count = len(self.controller.queue.ordered_tracks)
        if not 0 <= row < count or current_position < 0 or row == current_position:
            return
        target_position = (
            current_position if row < current_position else current_position + 1
        )
        self.controller.move_queue_item(row, target_position)
        self.queue_list.setCurrentRow(target_position)

    def _remove_queue_row(self, row: int) -> None:
        if 0 <= row < self.queue_list.count():
            self.controller.remove_queue_item(row)

    def _build_queue_context_menu(self, row: int) -> QMenu:
        """Build actions for one queue row, keeping the menu easy to test."""

        menu = QMenu(self)
        if not 0 <= row < len(self.controller.queue.ordered_tracks):
            return menu
        play_now_action = menu.addAction("Play Now")
        play_now_action.triggered.connect(lambda: self._play_queue_row(row))
        play_next_action = menu.addAction("Play Next")
        current_position = self.controller.queue.current_order_position
        play_next_action.setEnabled(current_position >= 0 and row != current_position)
        play_next_action.triggered.connect(lambda: self._move_queue_row_next(row))
        menu.addSeparator()
        remove_action = menu.addAction("Remove from Queue")
        remove_action.triggered.connect(lambda: self._remove_queue_row(row))
        return menu

    def _show_queue_context_menu(self, position) -> None:
        item = self.queue_list.itemAt(position)
        if item is None:
            return
        row = self.queue_list.row(item)
        self.queue_list.setCurrentRow(row)
        menu = self._build_queue_context_menu(row)
        menu.exec(self.queue_list.viewport().mapToGlobal(position))

    def _disconnect_queue_signal(self, *_args) -> None:
        """Stop receiving queue updates after this dialog has finished."""

        try:
            self.controller.queue_changed.disconnect(self._refresh_queue)
        except (RuntimeError, TypeError):
            pass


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
        if not self.controller.queue.ordered_tracks:
            return
        dialog = PlaybackQueueDialog(self.controller, self)
        dialog.exec()
        dialog.deleteLater()

    def _on_playback_error(self, message: str) -> None:
        self.track_artist_label.setToolTip(message)
        self.track_artist_label.setText("Playback unavailable")


def _format_time(milliseconds: int) -> str:
    seconds = max(0, int(milliseconds // 1000))
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
