"""Qt Multimedia playback controller for local audio files."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from meloreel.music.queue import PlaybackQueue, RepeatMode

logger = logging.getLogger("meloreel.music.playback")


class PlaybackController(QObject):
    """Own the media player and expose UI-friendly, testable playback actions."""

    track_changed = Signal(object)
    queue_changed = Signal(object, object)
    playback_state_changed = Signal(str)
    # QMediaPlayer emits qlonglong (64-bit) for both position and duration.
    # Use the matching Qt meta-type so signal-to-signal connections work in PySide6.
    position_changed = Signal("qlonglong")
    duration_changed = Signal("qlonglong")
    volume_changed = Signal(int)
    shuffle_changed = Signal(bool)
    repeat_changed = Signal(str)
    error_occurred = Signal(str)
    seeked = Signal("qlonglong")
    track_finished = Signal()
    track_changing = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.queue = PlaybackQueue()
        self._volume_percent = 70
        self._resume_position_ms = 0
        self._pending_start_position_ms: int | None = None
        self.audio_output.setVolume(self._volume_percent / 100)

        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.positionChanged.connect(self._on_position_updated)
        self.player.durationChanged.connect(self.duration_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.errorOccurred.connect(self._on_error_occurred)

    @property
    def current_track(self):
        return self.queue.current_track

    @property
    def volume_percent(self) -> int:
        return self._volume_percent

    def play_queue(
        self,
        tracks: list,
        start_index: int = 0,
        *,
        preserve_order: bool = False,
    ) -> None:
        """Replace the queue and start the requested track.

        Preserve order for this queue without changing the shuffle preference
        used when a later queue is created.
        """

        if not tracks:
            self.clear_queue()
            return
        self.queue.set_tracks(
            tracks,
            start_index,
            shuffle=False if preserve_order else None,
        )
        self._resume_position_ms = 0
        self._pending_start_position_ms = None
        self._emit_queue_changed()
        self._load_current(autoplay=True)

    def enqueue_tracks(self, tracks: list, *, play_next: bool = False) -> int:
        """Append tracks or insert them after the current item without interrupting playback.

        When the queue is empty, the first added item becomes current. Add to Queue
        leaves it stopped; Play Next starts it because there is no current item.
        """

        additions = list(tracks)
        if not additions:
            return 0

        if not self.queue.tracks:
            self.queue.set_tracks(additions, 0)
            self._resume_position_ms = 0
            self._pending_start_position_ms = None
            self._emit_queue_changed()
            self._load_current(autoplay=play_next)
            return len(additions)

        if play_next:
            self.queue.insert_next(additions)
        else:
            self.queue.append(additions)
        self._emit_queue_changed()
        return len(additions)

    def restore_queue(
        self,
        tracks: list,
        order: list[int] | tuple[int, ...],
        current_position: int,
        *,
        shuffle_enabled: bool,
        shuffle_current_queue: bool,
        repeat_mode: RepeatMode,
        resume_position_ms: int = 0,
    ) -> None:
        """Restore a saved queue and controls without automatically playing audio."""

        self.track_changing.emit()
        self.player.stop()
        self.player.setSource(QUrl())
        self._resume_position_ms = max(0, int(resume_position_ms))
        self._pending_start_position_ms = None
        current = self.queue.restore_state(
            tracks,
            order,
            current_position,
            shuffle_enabled=shuffle_enabled,
            shuffle_current_queue=shuffle_current_queue,
            repeat_mode=repeat_mode,
        )
        self.track_changed.emit(current)
        self._emit_queue_changed()
        self.shuffle_changed.emit(self.queue.shuffle_enabled)
        self.repeat_changed.emit(self.queue.repeat_mode.value)
        self.position_changed.emit(self._resume_position_ms)
        self.duration_changed.emit(0)

    @property
    def resume_position_ms(self) -> int:
        """Last known playhead position for the selected queue track."""

        return self._resume_position_ms

    def set_resume_position_ms(self, position_ms: int) -> None:
        """Update the saved playhead without requiring a loaded media source."""

        self._resume_position_ms = max(0, int(position_ms))
        self.position_changed.emit(self._resume_position_ms)

    def play(self) -> None:
        if self.queue.current_track is None:
            return
        if self._pending_start_position_ms is not None:
            if self.player.mediaStatus() in (
                QMediaPlayer.MediaStatus.LoadedMedia,
                QMediaPlayer.MediaStatus.BufferedMedia,
            ):
                self._start_pending_resume()
            return
        if self.player.source().isEmpty():
            resume_position = self._resume_position_ms
            self._load_current(autoplay=True, start_position_ms=resume_position)
            return
        self.player.play()

    def toggle_play_pause(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.play()

    def pause(self) -> None:
        self._resume_position_ms = max(0, int(self.player.position()))
        self.player.pause()

    def stop(self) -> None:
        self._resume_position_ms = 0
        self._pending_start_position_ms = None
        self.track_changing.emit()
        self.player.stop()
        if not self.player.source().isEmpty():
            self.player.setPosition(0)

    def move_queue_item(self, order_position: int, target_position: int) -> None:
        """Reorder one displayed queue item without interrupting current playback."""

        self.queue.move(order_position, target_position)
        self._emit_queue_changed()

    def remove_queue_item(self, order_position: int) -> None:
        """Remove a displayed queue item, advancing only when it was current."""

        removing_current = self.queue.current_order_position == order_position
        was_playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        if removing_current:
            self._resume_position_ms = 0
            self._pending_start_position_ms = None
        self.queue.remove(order_position)
        if not self.queue.tracks:
            self.clear_queue()
            return

        self._emit_queue_changed()
        if removing_current:
            self._load_current(autoplay=was_playing)

    def next_track(self) -> None:
        track = self.queue.next_track()
        if track is None:
            self._resume_position_ms = 0
            self.player.stop()
            return
        self._resume_position_ms = 0
        self._emit_queue_changed()
        self._load_current(autoplay=True)

    def previous_track(self) -> None:
        if self.player.position() > 3000:
            self.player.setPosition(0)
            self.seeked.emit(0)
            return
        track = self.queue.previous_track()
        if track is None:
            self._resume_position_ms = 0
            self.player.setPosition(0)
            return
        self._resume_position_ms = 0
        self._emit_queue_changed()
        self._load_current(autoplay=True)

    def seek(self, position_ms: int) -> None:
        if self.player.isSeekable():
            position = max(0, min(int(position_ms), self.player.duration()))
            self._resume_position_ms = position
            self.player.setPosition(position)
            self.seeked.emit(position)

    def set_volume(self, percent: int) -> None:
        self._volume_percent = max(0, min(100, int(percent)))
        self.audio_output.setVolume(self._volume_percent / 100)
        self.volume_changed.emit(self._volume_percent)

    def set_shuffle(self, enabled: bool) -> None:
        self.queue.set_shuffle(bool(enabled))
        self.shuffle_changed.emit(self.queue.shuffle_enabled)
        self._emit_queue_changed()

    def cycle_repeat_mode(self) -> RepeatMode:
        mode = self.queue.cycle_repeat_mode()
        self.repeat_changed.emit(mode.value)
        return mode

    def clear_queue(self) -> None:
        self.track_changing.emit()
        self.player.stop()
        self.player.setSource(QUrl())
        self.queue.clear()
        self._resume_position_ms = 0
        self._pending_start_position_ms = None
        self.track_changed.emit(None)
        self._emit_queue_changed()
        self.position_changed.emit(0)
        self.duration_changed.emit(0)

    def _load_current(
        self,
        *,
        autoplay: bool,
        start_position_ms: int = 0,
    ) -> None:
        track = self.queue.current_track
        self._resume_position_ms = max(0, int(start_position_ms))
        self._pending_start_position_ms = (
            self._resume_position_ms if autoplay and self._resume_position_ms > 0 else None
        )
        self.track_changing.emit()
        self.player.stop()
        if track is None:
            self._resume_position_ms = 0
            self._pending_start_position_ms = None
            self.track_changed.emit(None)
            return
        path = Path(track.path).expanduser()
        self.duration_changed.emit(0)
        self.track_changed.emit(track)
        if not path.is_file():
            self._resume_position_ms = 0
            self._pending_start_position_ms = None
            self.player.setSource(QUrl())
            message = f"This audio file is no longer available: {path}"
            self.error_occurred.emit(message)
            logger.warning(message)
            return
        self.player.setSource(QUrl.fromLocalFile(str(path.resolve())))
        self.position_changed.emit(self._resume_position_ms)
        if autoplay:
            if self._pending_start_position_ms is None:
                self.player.play()
            elif self.player.mediaStatus() in (
                QMediaPlayer.MediaStatus.LoadedMedia,
                QMediaPlayer.MediaStatus.BufferedMedia,
            ):
                self._start_pending_resume()

    def _on_position_updated(self, position_ms: int) -> None:
        self._resume_position_ms = max(0, int(position_ms))
        self.position_changed.emit(self._resume_position_ms)

    def _start_pending_resume(self) -> None:
        """Seek to the saved position after media is loaded, then begin playback."""

        requested_position = self._pending_start_position_ms
        if requested_position is None:
            return
        self._pending_start_position_ms = None
        duration = max(0, int(self.player.duration()))
        position = requested_position
        if duration > 0 and position >= duration:
            position = max(0, duration - 1000)
        if position > 0 and self.player.isSeekable():
            self.player.setPosition(position)
            self._resume_position_ms = position
            self.seeked.emit(position)
        else:
            self._resume_position_ms = 0
            self.position_changed.emit(0)
        self.player.play()

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            label = "playing"
        elif state == QMediaPlayer.PlaybackState.PausedState:
            label = "paused"
        else:
            label = "stopped"
        self.playback_state_changed.emit(label)

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status in (
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        ) and self._pending_start_position_ms is not None:
            self._start_pending_resume()
        if status != QMediaPlayer.MediaStatus.EndOfMedia:
            return
        self._resume_position_ms = 0
        self._pending_start_position_ms = None
        self.track_finished.emit()
        track = self.queue.next_track(natural_end=True)
        if track is None:
            self.player.stop()
            return
        self._emit_queue_changed()
        self._load_current(autoplay=True)

    def _on_error_occurred(self, _error: QMediaPlayer.Error, error_string: str) -> None:
        self._pending_start_position_ms = None
        self._resume_position_ms = 0
        message = error_string.strip() or "The media backend could not play this audio file."
        logger.error("Audio playback error: %s", message)
        self.error_occurred.emit(message)

    def _emit_queue_changed(self) -> None:
        self.queue_changed.emit(self.queue.ordered_tracks, self.queue.current_order_position)

    def shutdown(self) -> None:
        self.player.stop()
        self.player.setSource(QUrl())
