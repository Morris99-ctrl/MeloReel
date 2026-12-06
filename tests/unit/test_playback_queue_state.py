from pathlib import Path

import pytest

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Track
from meloreel.database.models.app_setting import AppSetting
from meloreel.music.library import MusicLibraryService
from meloreel.music.queue import PlaybackQueue, RepeatMode
from meloreel.music.queue_state import (
    PlaybackQueueState,
    PlaybackQueueStateService,
)


def make_database(path: Path) -> Database:
    database = Database.from_path(path)
    database.initialize()
    return database


def test_queue_state_round_trip_preserves_order_position_and_modes(
    tmp_path: Path,
) -> None:
    database = make_database(tmp_path / "meloreel.db")
    service = PlaybackQueueStateService(database)
    expected = PlaybackQueueState(
        track_ids=(11, 22, 33, 44),
        order=(2, 0, 3, 1),
        current_position=2,
        shuffle_enabled=True,
        shuffle_current_queue=True,
        repeat_mode=RepeatMode.ALL,
        position_ms=42_000,
    )
    try:
        assert service.save(expected) == expected
        assert service.load() == expected
    finally:
        database.close()


def test_queue_state_defaults_and_empty_queue_are_persisted(
    tmp_path: Path,
) -> None:
    database = make_database(tmp_path / "meloreel.db")
    service = PlaybackQueueStateService(database)
    try:
        assert service.load() == PlaybackQueueState()
        empty_with_modes = PlaybackQueueState(
            shuffle_enabled=True,
            repeat_mode=RepeatMode.ONE,
        )
        service.save(empty_with_modes)
        assert service.load() == empty_with_modes
    finally:
        database.close()


def test_corrupt_or_unknown_queue_state_falls_back_safely(
    tmp_path: Path,
) -> None:
    database = make_database(tmp_path / "meloreel.db")
    service = PlaybackQueueStateService(database)
    try:
        with database.session() as session:
            session.add(
                AppSetting(key="playback.queue.state.v1", value="{not-json")
            )
        assert service.load() == PlaybackQueueState()

        with database.session() as session:
            row = session.get(AppSetting, "playback.queue.state.v1")
            assert row is not None
            row.value = '{"version":99,"track_ids":[],"order":[]}'
        assert service.load() == PlaybackQueueState()
    finally:
        database.close()


@pytest.mark.parametrize(
    ("state", "message"),
    [
        (PlaybackQueueState(track_ids=(0,)), "track_ids"),
        (PlaybackQueueState(track_ids=(True,)), "track_ids"),
        (PlaybackQueueState(track_ids=(1, 2), order=(0, 0)), "order"),
        (PlaybackQueueState(track_ids=(1,), order=(0,), current_position=1), "current_position"),
        (PlaybackQueueState(shuffle_enabled=1), "shuffle_enabled"),
        (PlaybackQueueState(repeat_mode="all"), "repeat_mode"),
        (PlaybackQueueState(position_ms=-1), "position_ms"),
        (PlaybackQueueState(position_ms=True), "position_ms"),
    ],
)
def test_queue_state_rejects_invalid_snapshots(
    tmp_path: Path,
    state: PlaybackQueueState,
    message: str,
) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        with pytest.raises(ValueError, match=message):
            PlaybackQueueStateService(database).save(state)
    finally:
        database.close()


def test_playback_queue_restores_exact_shuffle_order_and_current_track() -> None:
    queue = PlaybackQueue[str]()
    current = queue.restore_state(
        ["A", "B", "C", "D"],
        (2, 0, 3, 1),
        2,
        shuffle_enabled=True,
        shuffle_current_queue=True,
        repeat_mode=RepeatMode.ALL,
    )
    assert current == "D"
    assert queue.tracks == ("A", "B", "C", "D")
    assert queue.order_indices == (2, 0, 3, 1)
    assert queue.ordered_tracks == ("C", "A", "D", "B")
    assert queue.current_order_position == 2
    assert queue.shuffle_enabled is True
    assert queue.repeat_mode is RepeatMode.ALL

    assert queue.next_track() == "B"
    queue.set_shuffle(False)
    assert queue.current_track == "B"
    assert queue.next_track() == "C"


def test_restored_repeat_all_honours_preserve_order_override() -> None:
    queue = PlaybackQueue[str]()
    queue.restore_state(
        ["A", "B", "C"],
        (0, 1, 2),
        1,
        shuffle_enabled=True,
        shuffle_current_queue=False,
        repeat_mode=RepeatMode.ALL,
    )
    assert queue.shuffle_enabled is True
    assert queue.shuffle_current_queue is False
    assert queue.next_track() == "C"
    assert queue.next_track() == "A"


def test_playback_queue_rejects_invalid_restore_order() -> None:
    queue = PlaybackQueue[str]()
    with pytest.raises(ValueError, match="permutation"):
        queue.restore_state(
            ["A", "B"],
            (0, 0),
            0,
            shuffle_enabled=False,
            shuffle_current_queue=False,
            repeat_mode=RepeatMode.OFF,
        )
    with pytest.raises(IndexError, match="current_position"):
        queue.restore_state(
            ["A"],
            (0,),
            -1,
            shuffle_enabled=False,
            shuffle_current_queue=False,
            repeat_mode=RepeatMode.OFF,
        )


def test_library_loads_available_queue_tracks_in_requested_order(
    tmp_path: Path,
) -> None:
    database = make_database(tmp_path / "meloreel.db")
    music_path = tmp_path / "music"
    music_path.mkdir()
    try:
        with database.session() as session:
            location = LibraryLocation(path=str(music_path), media_type="music")
            session.add(location)
            session.flush()
            first = Track(
                library_location_id=location.id,
                path=str(music_path / "first.mp3"),
                file_size=10,
                modified_at_ns=1,
                title="First",
            )
            second = Track(
                library_location_id=location.id,
                path=str(music_path / "second.mp3"),
                file_size=20,
                modified_at_ns=2,
                title="Second",
            )
            unavailable = Track(
                library_location_id=location.id,
                path=str(music_path / "unavailable.mp3"),
                file_size=30,
                modified_at_ns=3,
                title="Unavailable",
                is_available=False,
            )
            session.add_all([first, second, unavailable])
            session.flush()
            first_id, second_id, unavailable_id = first.id, second.id, unavailable.id

        service = MusicLibraryService(database, tmp_path / "artwork")
        tracks = service.list_tracks_by_ids(
            [second_id, unavailable_id, first_id, second_id]
        )
        assert [track.id for track in tracks] == [
            second_id,
            first_id,
            second_id,
        ]
        assert [track.title for track in tracks] == ["Second", "First", "Second"]
        assert service.list_tracks_by_ids([]) == []
        with pytest.raises(ValueError, match="positive integers"):
            service.list_tracks_by_ids([0])
    finally:
        database.close()



def test_queue_state_loads_legacy_version_one_without_resume_position(
    tmp_path: Path,
) -> None:
    database = make_database(tmp_path / "meloreel.db")
    try:
        with database.session() as session:
            session.add(
                AppSetting(
                    key="playback.queue.state.v1",
                    value='{"version":1,"track_ids":[11],"order":[0],'
                    '"current_position":0,"shuffle_enabled":false,'
                    '"shuffle_current_queue":false,"repeat_mode":"off"}',
                )
            )
        state = PlaybackQueueStateService(database).load()
        assert state.track_ids == (11,)
        assert state.position_ms == 0
    finally:
        database.close()
