"""Validated persistence for the active local playback queue."""

from __future__ import annotations

import json
from dataclasses import dataclass

from sqlalchemy import select

from meloreel.database.connection import Database
from meloreel.database.models.app_setting import AppSetting
from meloreel.music.queue import RepeatMode


_QUEUE_STATE_KEY = "playback.queue.state.v1"
_MAX_QUEUE_TRACKS = 50_000


@dataclass(frozen=True, slots=True)
class PlaybackQueueState:
    """Serializable queue order and controls, without media paths or file content."""

    track_ids: tuple[int, ...] = ()
    order: tuple[int, ...] = ()
    current_position: int = -1
    shuffle_enabled: bool = False
    shuffle_current_queue: bool = False
    repeat_mode: RepeatMode = RepeatMode.OFF
    position_ms: int = 0


class PlaybackQueueStateService:
    """Persist playback queue identifiers in the existing app_settings table."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def load(self) -> PlaybackQueueState:
        """Load a validated snapshot, falling back safely for corrupt old values."""

        with self.database.session() as session:
            row = session.get(AppSetting, _QUEUE_STATE_KEY)
            raw_value = row.value if row is not None else None

        if not raw_value or len(raw_value) > 2_000_000:
            return PlaybackQueueState()
        try:
            payload = json.loads(raw_value)
            if not isinstance(payload, dict) or payload.get("version") not in (1, 2):
                return PlaybackQueueState()
            state = PlaybackQueueState(
                track_ids=tuple(payload.get("track_ids", ())),
                order=tuple(payload.get("order", ())),
                current_position=payload.get("current_position", -1),
                shuffle_enabled=payload.get("shuffle_enabled", False),
                shuffle_current_queue=payload.get(
                    "shuffle_current_queue",
                    payload.get("shuffle_enabled", False),
                ),
                repeat_mode=RepeatMode(payload.get("repeat_mode", RepeatMode.OFF.value)),
                position_ms=payload.get("position_ms", 0),
            )
            self._validate(state)
        except (TypeError, ValueError, json.JSONDecodeError):
            return PlaybackQueueState()
        return state

    def save(self, state: PlaybackQueueState) -> PlaybackQueueState:
        """Validate and save one queue snapshot as a single JSON value."""

        self._validate(state)
        payload = {
            "version": 2,
            "track_ids": list(state.track_ids),
            "order": list(state.order),
            "current_position": state.current_position,
            "shuffle_enabled": state.shuffle_enabled,
            "shuffle_current_queue": state.shuffle_current_queue,
            "repeat_mode": state.repeat_mode.value,
            "position_ms": state.position_ms,
        }
        value = json.dumps(payload, separators=(",", ":"), ensure_ascii=True)
        if len(value) > 2_000_000:
            raise ValueError("playback queue state is too large to persist")

        with self.database.session() as session:
            row = session.get(AppSetting, _QUEUE_STATE_KEY)
            if row is None:
                session.add(AppSetting(key=_QUEUE_STATE_KEY, value=value))
            else:
                row.value = value
        return state

    @staticmethod
    def _validate(state: PlaybackQueueState) -> None:
        if not isinstance(state, PlaybackQueueState):
            raise TypeError("state must be a PlaybackQueueState")
        if len(state.track_ids) > _MAX_QUEUE_TRACKS:
            raise ValueError(f"track_ids cannot contain more than {_MAX_QUEUE_TRACKS:,} entries")
        if any(
            isinstance(track_id, bool) or not isinstance(track_id, int) or track_id <= 0
            for track_id in state.track_ids
        ):
            raise ValueError("track_ids must contain positive integers")
        if any(
            isinstance(index, bool) or not isinstance(index, int)
            for index in state.order
        ):
            raise ValueError("order must contain integer indexes")
        if len(state.order) != len(state.track_ids) or set(state.order) != set(
            range(len(state.track_ids))
        ):
            raise ValueError("order must be a complete permutation of track indexes")
        if not state.track_ids:
            if state.current_position != -1:
                raise ValueError("an empty queue must have current_position -1")
        elif (
            isinstance(state.current_position, bool)
            or not isinstance(state.current_position, int)
            or not 0 <= state.current_position < len(state.order)
        ):
            raise ValueError("current_position must identify an entry in the playback order")
        if not isinstance(state.shuffle_enabled, bool):
            raise ValueError("shuffle_enabled must be a boolean")
        if not isinstance(state.shuffle_current_queue, bool):
            raise ValueError("shuffle_current_queue must be a boolean")
        if not isinstance(state.repeat_mode, RepeatMode):
            raise ValueError("repeat_mode must be a RepeatMode")
        if (
            isinstance(state.position_ms, bool)
            or not isinstance(state.position_ms, int)
            or not 0 <= state.position_ms <= 604_800_000
        ):
            raise ValueError("position_ms must be an integer between 0 and 604800000")
