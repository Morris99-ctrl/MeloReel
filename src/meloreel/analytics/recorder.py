"""Pure listening-session recorder with no Qt dependency."""

from __future__ import annotations

import logging
from typing import Callable

from meloreel.analytics.service import ListeningAnalyticsService
from meloreel.music.library import TrackListItem

logger = logging.getLogger("meloreel.analytics.recorder")


class ListeningSessionRecorder:
    """Accumulate genuine playhead progress and persist durable checkpoints."""

    def __init__(
        self,
        service: ListeningAnalyticsService,
        *,
        checkpoint_seconds: float = 5.0,
        on_update: Callable[[], None] | None = None,
    ) -> None:
        self.service = service
        self.checkpoint_seconds = max(1.0, float(checkpoint_seconds))
        self.on_update = on_update
        self.session_id: int | None = None
        self.last_session_id: int | None = None
        self.track: TrackListItem | None = None
        self.listened_seconds = 0.0
        self._pending_seconds = 0.0
        self._last_position_ms: int | None = None
        self._last_position_for_storage = 0
        self._last_monotonic: float | None = None
        self._qualified_play = False
        self._completed = False

    @property
    def is_active(self) -> bool:
        return self.session_id is not None

    def start(self, track: TrackListItem, position_ms: int, monotonic_now: float) -> None:
        """Start a new listening session for a newly playing track."""

        self.finish()
        self.track = track
        self.session_id = self.service.start_session(track)
        self.last_session_id = self.session_id
        self.listened_seconds = 0.0
        self._pending_seconds = 0.0
        self._qualified_play = False
        self._completed = False
        self._last_position_for_storage = max(0, int(position_ms))
        self.rebase(position_ms, monotonic_now)
        logger.debug("Started listening session %s for track %s", self.session_id, track.id)

    def resume(self, position_ms: int, monotonic_now: float) -> None:
        """Resume sampling after a pause without creating a second play."""

        if self.session_id is not None:
            self.rebase(position_ms, monotonic_now)

    def rebase(self, position_ms: int, monotonic_now: float) -> None:
        """Reset the playhead baseline after a seek or state transition."""

        self._last_position_ms = max(0, int(position_ms))
        self._last_position_for_storage = self._last_position_ms
        self._last_monotonic = float(monotonic_now)

    def sample(self, position_ms: int, monotonic_now: float) -> float:
        """Record plausible forward media progress; return newly counted seconds.

        A seek is not listening time. Negative movement and implausibly large
        jumps are treated as discontinuities and only reset the baseline.
        """

        if self.session_id is None:
            return 0.0
        current_position = max(0, int(position_ms))
        current_time = float(monotonic_now)
        if self._last_position_ms is None or self._last_monotonic is None:
            self.rebase(current_position, current_time)
            return 0.0

        elapsed = current_time - self._last_monotonic
        position_delta = current_position - self._last_position_ms
        self.rebase(current_position, current_time)
        if elapsed <= 0 or position_delta <= 0:
            return 0.0

        media_seconds = position_delta / 1000.0
        # A generous tolerance accommodates timer jitter and delayed Qt updates,
        # while rejecting manual forward seeks and decoder repositioning.
        if media_seconds > (elapsed * 1.8 + 0.35):
            return 0.0

        accepted = min(media_seconds, elapsed)
        if accepted <= 0:
            return 0.0

        self.listened_seconds += accepted
        self._pending_seconds += accepted
        newly_qualified = self._update_qualified_status()
        if self._pending_seconds >= self.checkpoint_seconds or newly_qualified:
            self.flush(current_position)
        return accepted

    def pause(self, position_ms: int, monotonic_now: float) -> None:
        """Capture the final progress interval when playback is paused."""

        if self.session_id is None:
            return
        self.sample(position_ms, monotonic_now)
        self.flush(position_ms)
        self._last_position_ms = None
        self._last_monotonic = None

    def mark_completed(self) -> None:
        """Mark natural end-of-media, even if Qt has already stopped the player."""

        session_id = self.session_id or self.last_session_id
        if session_id is None:
            return
        self._completed = True
        self.service.mark_completed(session_id)
        self._notify()

    def flush(self, position_ms: int | None = None) -> None:
        if self.session_id is None or self.track is None:
            return
        current_position = (
            max(0, int(position_ms))
            if position_ms is not None
            else self._last_position_for_storage
        )
        self._update_qualified_status()
        self.service.checkpoint_session(
            self.session_id,
            listened_seconds=self.listened_seconds,
            last_position_ms=current_position,
            qualified_play=self._qualified_play,
        )
        self._pending_seconds = 0.0
        self._notify()

    def finish(self) -> None:
        """Persist and close the current session without counting a stop/seek."""

        if self.session_id is None:
            return
        session_id = self.session_id
        self.service.finish_session(
            session_id,
            listened_seconds=self.listened_seconds,
            last_position_ms=self._last_position_for_storage,
            qualified_play=self._qualified_play,
            completed=self._completed,
        )
        logger.debug(
            "Finished listening session %s after %.2f seconds",
            session_id,
            self.listened_seconds,
        )
        self.last_session_id = session_id
        self.session_id = None
        self.track = None
        self._last_position_ms = None
        self._last_monotonic = None
        self._pending_seconds = 0.0
        self._notify()

    def shutdown(self, position_ms: int | None = None, monotonic_now: float | None = None) -> None:
        """Capture a final in-flight sample when the application closes."""

        if self.session_id is None:
            return
        if position_ms is not None and monotonic_now is not None:
            self.sample(position_ms, monotonic_now)
        self.flush(position_ms)
        self.finish()

    def _update_qualified_status(self) -> bool:
        if self._qualified_play or self.track is None:
            return False
        duration = self.track.duration_seconds
        threshold = 30.0
        if duration is not None and 0 < duration < 30.0:
            threshold = max(0.5, duration * 0.5)
        if self.listened_seconds >= threshold:
            self._qualified_play = True
            return True
        return False

    def _notify(self) -> None:
        if self.on_update is not None:
            self.on_update()

