"""Deterministic in-memory playback queue and repeat/shuffle behaviour."""

from __future__ import annotations

import random
from enum import StrEnum
from typing import Generic, TypeVar

T = TypeVar("T")


class RepeatMode(StrEnum):
    OFF = "off"
    ALL = "all"
    ONE = "one"


class PlaybackQueue(Generic[T]):
    """Manage queue order without depending on Qt or the media backend."""

    def __init__(self, *, random_source: random.Random | None = None) -> None:
        self._random = random_source or random.Random()
        self._tracks: list[T] = []
        self._order: list[int] = []
        self._order_position = -1
        self.shuffle_enabled = False
        self._shuffle_current_queue = False
        self.repeat_mode = RepeatMode.OFF

    @property
    def tracks(self) -> tuple[T, ...]:
        return tuple(self._tracks)

    @property
    def current_index(self) -> int | None:
        if not self._tracks or self._order_position < 0:
            return None
        return self._order[self._order_position]

    @property
    def current_track(self) -> T | None:
        index = self.current_index
        return self._tracks[index] if index is not None else None

    @property
    def current_order_position(self) -> int:
        return self._order_position

    @property
    def ordered_tracks(self) -> tuple[T, ...]:
        """Tracks in the actual playback order, including the shuffle order."""
        return tuple(self._tracks[index] for index in self._order)

    @property
    def order_indices(self) -> tuple[int, ...]:
        """Indexes into tracks that describe the current playback order."""
        return tuple(self._order)

    @property
    def shuffle_current_queue(self) -> bool:
        """Whether repeat-all should reshuffle this queue at the next cycle."""
        return self._shuffle_current_queue

    def restore_state(
        self,
        tracks: list[T],
        order: list[int] | tuple[int, ...],
        current_position: int,
        *,
        shuffle_enabled: bool,
        shuffle_current_queue: bool,
        repeat_mode: RepeatMode,
    ) -> T | None:
        """Restore an exact queue snapshot without starting media playback."""

        indexes = tuple(order)
        if any(isinstance(index, bool) or not isinstance(index, int) for index in indexes):
            raise ValueError("order must contain integer indexes")
        if len(indexes) != len(tracks) or set(indexes) != set(range(len(tracks))):
            raise ValueError("order must be a complete permutation of track indexes")
        if tracks:
            if (
                isinstance(current_position, bool)
                or not isinstance(current_position, int)
                or not 0 <= current_position < len(indexes)
            ):
                raise IndexError("current_position is outside the playback queue")
        elif current_position != -1:
            raise IndexError("an empty queue must use current_position -1")
        if not isinstance(shuffle_enabled, bool):
            raise ValueError("shuffle_enabled must be a boolean")
        if not isinstance(shuffle_current_queue, bool):
            raise ValueError("shuffle_current_queue must be a boolean")

        self._tracks = list(tracks)
        self._order = list(indexes)
        self._order_position = current_position
        self.shuffle_enabled = shuffle_enabled
        self._shuffle_current_queue = shuffle_current_queue
        self.repeat_mode = RepeatMode(repeat_mode)
        return self.current_track

    def set_tracks(
        self,
        tracks: list[T],
        start_index: int = 0,
        *,
        shuffle: bool | None = None,
    ) -> T | None:
        """Replace the queue, optionally overriding shuffle for this queue only."""

        if tracks and not 0 <= start_index < len(tracks):
            raise IndexError("start_index is outside the playback queue")
        self._tracks = list(tracks)
        self._order = list(range(len(self._tracks)))
        self._shuffle_current_queue = (
            self.shuffle_enabled if shuffle is None else bool(shuffle)
        )
        if self._shuffle_current_queue and len(self._order) > 1:
            selected = self._order.pop(start_index)
            self._random.shuffle(self._order)
            self._order.insert(0, selected)
            self._order_position = 0
        elif self._tracks:
            self._order_position = start_index
        else:
            self._order_position = -1
        return self.current_track

    def append(self, tracks: list[T]) -> T | None:
        """Append entries after the existing playback order without changing the current item."""

        additions = list(tracks)
        if not additions:
            return self.current_track
        if not self._tracks:
            return self.set_tracks(additions)

        first_index = len(self._tracks)
        self._tracks.extend(additions)
        self._order.extend(range(first_index, first_index + len(additions)))
        return self.current_track

    def insert_next(self, tracks: list[T]) -> T | None:
        """Insert entries immediately after the current item without disturbing playback."""

        additions = list(tracks)
        if not additions:
            return self.current_track
        if not self._tracks:
            return self.set_tracks(additions)

        first_index = len(self._tracks)
        self._tracks.extend(additions)
        insertion_position = self._order_position + 1
        self._order[insertion_position:insertion_position] = range(
            first_index,
            first_index + len(additions),
        )
        return self.current_track

    def clear(self) -> None:
        self._tracks.clear()
        self._order.clear()
        self._order_position = -1

    def set_shuffle(self, enabled: bool) -> None:
        if self.shuffle_enabled == enabled:
            return
        current = self.current_index
        self.shuffle_enabled = enabled
        self._shuffle_current_queue = enabled
        if current is None:
            self._order = list(range(len(self._tracks)))
            self._order_position = -1
            return
        if enabled:
            played = self._order[: self._order_position + 1]
            remaining = [index for index in range(len(self._tracks)) if index not in played]
            self._random.shuffle(remaining)
            self._order = played + remaining
            self._order_position = len(played) - 1
        else:
            self._order = list(range(len(self._tracks)))
            self._order_position = self._order.index(current)

    def set_repeat_mode(self, mode: RepeatMode) -> None:
        self.repeat_mode = RepeatMode(mode)

    def cycle_repeat_mode(self) -> RepeatMode:
        modes = (RepeatMode.OFF, RepeatMode.ALL, RepeatMode.ONE)
        self.repeat_mode = modes[(modes.index(self.repeat_mode) + 1) % len(modes)]
        return self.repeat_mode

    def move(self, order_position: int, target_position: int) -> T | None:
        """Move one displayed queue item while keeping the current track selected."""

        if not 0 <= order_position < len(self._order):
            raise IndexError("order_position is outside the playback queue")
        if not 0 <= target_position < len(self._order):
            raise IndexError("target_position is outside the playback queue")
        if order_position == target_position:
            return self.current_track

        current_index = self.current_index
        moved_index = self._order.pop(order_position)
        self._order.insert(target_position, moved_index)
        self._order_position = (
            self._order.index(current_index) if current_index is not None else -1
        )
        return self.current_track

    def remove(self, order_position: int) -> T | None:
        """Remove a displayed queue item and keep the current track stable.

        Removing the current item selects the next item at the same displayed
        position, or the previous final item when the removed row was last.
        """

        if not 0 <= order_position < len(self._order):
            raise IndexError("order_position is outside the playback queue")

        current_index = self.current_index
        removing_current = self._order_position == order_position
        removed_index = self._order.pop(order_position)
        del self._tracks[removed_index]
        self._order = [
            index - 1 if index > removed_index else index
            for index in self._order
        ]

        if not self._tracks:
            self._order_position = -1
            return None
        if removing_current:
            self._order_position = min(order_position, len(self._order) - 1)
        elif current_index is None:
            self._order_position = -1
        else:
            adjusted_current = current_index - (1 if current_index > removed_index else 0)
            self._order_position = self._order.index(adjusted_current)
        return self.current_track

    def next_track(self, *, natural_end: bool = False) -> T | None:
        if self.current_track is None:
            return None
        if natural_end and self.repeat_mode is RepeatMode.ONE:
            return self.current_track
        if self._order_position + 1 < len(self._order):
            self._order_position += 1
            return self.current_track
        if self.repeat_mode is RepeatMode.ALL and self._tracks:
            if self._shuffle_current_queue:
                self._order = list(range(len(self._tracks)))
                self._random.shuffle(self._order)
            else:
                self._order = list(range(len(self._tracks)))
            if len(self._order) > 1 and self._order[0] == self.current_index:
                self._order.append(self._order.pop(0))
            self._order_position = 0
            return self.current_track
        return None

    def previous_track(self) -> T | None:
        if self.current_track is None:
            return None
        if self._order_position > 0:
            self._order_position -= 1
            return self.current_track
        if self.repeat_mode is RepeatMode.ALL and self._order:
            self._order_position = len(self._order) - 1
            return self.current_track
        return None

    def snapshot(self) -> tuple[tuple[T, ...], int | None]:
        return self.tracks, self.current_index
