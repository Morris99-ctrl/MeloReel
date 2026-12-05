"""Qt bridge from QMediaPlayer lifecycle to durable listening analytics."""

from __future__ import annotations

import logging
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtMultimedia import QMediaPlayer

from meloreel.analytics.recorder import ListeningSessionRecorder
from meloreel.analytics.service import ListeningAnalyticsService
from meloreel.database.connection import Database
from meloreel.music.library import TrackListItem
from meloreel.music.playback import PlaybackController

logger = logging.getLogger("meloreel.analytics.tracker")


class PlaybackAnalyticsTracker(QObject):
    """Bridge QMediaPlayer lifecycle to the durable listening recorder."""

    report_changed = Signal()

    def __init__(
        self,
        database: Database,
        playback_controller: PlaybackController,
        parent: QObject | None = None,
        *,
        sample_interval_ms: int = 1000,
    ) -> None:
        super().__init__(parent)
        self.playback_controller = playback_controller
        self.service = ListeningAnalyticsService(database)
        recovered = self.service.recover_interrupted_sessions()
        if recovered:
            logger.warning("Closed %s interrupted listening session(s).", recovered)
        self.recorder = ListeningSessionRecorder(self.service, on_update=self.report_changed.emit)
        self._current_track: TrackListItem | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(max(250, int(sample_interval_ms)))
        self._timer.timeout.connect(self._sample_current_playback)

        playback_controller.track_changing.connect(self._on_track_changing)
        playback_controller.track_changed.connect(self._on_track_changed)
        playback_controller.playback_state_changed.connect(self._on_playback_state_changed)
        playback_controller.seeked.connect(self._on_seeked)
        playback_controller.track_finished.connect(self._on_track_finished)
        self._timer.start()

    def _on_track_changing(self) -> None:
        if self.recorder.is_active:
            self.recorder.sample(
                int(self.playback_controller.player.position()), time.monotonic()
            )
            self.recorder.finish()

    def _on_track_changed(self, track: object) -> None:
        self.recorder.finish()
        self._current_track = track if isinstance(track, TrackListItem) else None

    def _on_playback_state_changed(self, state: str) -> None:
        player = self.playback_controller.player
        position = int(player.position())
        now = time.monotonic()
        if state == "playing":
            if self._current_track is None:
                current = self.playback_controller.current_track
                self._current_track = current if isinstance(current, TrackListItem) else None
            if self._current_track is not None:
                if self.recorder.is_active:
                    self.recorder.resume(position, now)
                else:
                    self.recorder.start(self._current_track, position, now)
        elif state == "paused":
            self.recorder.pause(position, now)
        elif state == "stopped":
            if self.recorder.is_active:
                self.recorder.sample(position, now)
            self.recorder.finish()

    def _on_seeked(self, position_ms: int) -> None:
        self.recorder.rebase(int(position_ms), time.monotonic())

    def _on_track_finished(self) -> None:
        if self.recorder.is_active:
            self.recorder.sample(
                int(self.playback_controller.player.position()), time.monotonic()
            )
        self.recorder.mark_completed()
        self.recorder.finish()

    def _sample_current_playback(self) -> None:
        if self.playback_controller.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            return
        if not self.recorder.is_active:
            current = self.playback_controller.current_track
            if isinstance(current, TrackListItem):
                self._current_track = current
                self.recorder.start(current, int(self.playback_controller.player.position()), time.monotonic())
            return
        self.recorder.sample(
            int(self.playback_controller.player.position()),
            time.monotonic(),
        )

    def refresh_requested(self) -> None:
        self.report_changed.emit()

    def shutdown(self) -> None:
        player = self.playback_controller.player
        position = int(player.position())
        now = time.monotonic()
        if player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.recorder.shutdown(position, now)
        else:
            self.recorder.finish()
        self._timer.stop()
