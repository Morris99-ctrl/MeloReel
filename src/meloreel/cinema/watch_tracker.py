"""Qt timer bridge that records actual forward movie playback progress."""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QTimer
from PySide6.QtMultimedia import QMediaPlayer

from meloreel.cinema.watch_history import MovieWatchService
from meloreel.database.connection import Database
from meloreel.cinema.playback import MoviePlaybackController


class MovieWatchTracker(QObject):
    """Checkpoint watch time while playing; seeks and pauses do not count."""

    def __init__(
        self,
        database: Database,
        controller: MoviePlaybackController,
        movie_id: int,
        parent: QObject | None = None,
        *,
        sample_interval_ms: int = 1000,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self.movie_id = int(movie_id)
        self.service = MovieWatchService(database)
        self.session_id: int | None = None
        self._last_position_ms: int | None = None
        self._last_monotonic: float | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(max(250, int(sample_interval_ms)))
        self._timer.timeout.connect(self.sample)
        self._stop_finish_timer = QTimer(self)
        self._stop_finish_timer.setSingleShot(True)
        self._stop_finish_timer.timeout.connect(self._finish_after_stopped)
        controller.playback_state_changed.connect(self._on_state_changed)
        controller.seeked.connect(self._on_seeked)
        controller.duration_changed.connect(self._on_duration_changed)
        controller.finished.connect(self._on_finished)
        self._timer.start()

    def _on_state_changed(self, state: str) -> None:
        if state == "playing":
            self._start_session_if_needed()
        elif state == "paused":
            self.sample()
            self._finish(completed=False)
        elif state == "stopped":
            self.sample()
            # Media status and playback-state notifications can arrive in either
            # order. Defer the final decision one event-loop turn so EndOfMedia
            # has a chance to become visible before a manual stop is recorded.
            self._stop_finish_timer.start(0)

    def _start_session_if_needed(self) -> None:
        if self.session_id is not None:
            return
        position = self.controller.position_ms
        self.session_id = self.service.begin(self.movie_id, position / 1000.0)
        self._last_position_ms = position
        self._last_monotonic = time.monotonic()

    def _on_duration_changed(self, duration_ms: int) -> None:
        if duration_ms > 0:
            self.service.update_runtime(self.movie_id, duration_ms / 1000.0)

    def _on_seeked(self, position_ms: int) -> None:
        self._last_position_ms = int(position_ms)
        self._last_monotonic = time.monotonic()

    def sample(self) -> None:
        if self.session_id is None:
            return
        position = self.controller.position_ms
        now = time.monotonic()
        watched_delta = 0.0
        if self._last_position_ms is not None and self._last_monotonic is not None:
            wall_delta = max(0.0, now - self._last_monotonic)
            media_delta = (position - self._last_position_ms) / 1000.0
            # Normal playback should advance roughly in step with wall time.
            # Large jumps indicate a seek or decoder discontinuity, not watched time.
            if 0.0 < media_delta <= max(4.0, wall_delta * 2.5):
                watched_delta = min(media_delta, wall_delta * 1.75 + 0.25)
        self.service.checkpoint(self.session_id, position / 1000.0, watched_delta)
        self._last_position_ms = position
        self._last_monotonic = now

    def _finish_after_stopped(self) -> None:
        completed = self.controller.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia
        self._finish(completed=completed)

    def _on_finished(self) -> None:
        self.sample()
        self._finish(completed=True)

    def _finish(self, *, completed: bool) -> None:
        if self.session_id is None:
            return
        self.service.finish(
            self.session_id,
            self.controller.position_ms / 1000.0,
            completed=completed,
            duration_seconds=self.controller.duration_ms / 1000.0,
        )
        self.session_id = None
        self._last_position_ms = None
        self._last_monotonic = None

    def shutdown(self) -> None:
        if self.session_id is not None:
            self.sample()
            self._finish(completed=False)
        self._timer.stop()
