from pathlib import Path

import pytest
from PySide6.QtMultimedia import QMediaPlayer

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Track
from meloreel.music.queue import RepeatMode
from meloreel.music.queue_state import (
    PlaybackQueueState,
    PlaybackQueueStateService,
)
from meloreel.ui.main_window import MainWindow


def _read_javascript(qtbot, window: MainWindow, expression: str):
    result = {"value": None}

    def read_value() -> None:
        window.vault_view.page().runJavaScript(
            expression, lambda value: result.update(value=value)
        )

    qtbot.waitUntil(lambda: (read_value(), result["value"] is not None)[1], timeout=5000)
    return result["value"]


def _seed_tracks(database: Database, music_path: Path) -> tuple[int, int, int]:
    music_path.mkdir()
    file_paths = [music_path / f"track-{index}.mp3" for index in range(3)]
    for index, file_path in enumerate(file_paths):
        file_path.write_bytes(f"audio-{index}".encode("ascii"))

    with database.session() as session:
        location = LibraryLocation(path=str(music_path), media_type="music")
        session.add(location)
        session.flush()
        tracks = [
            Track(
                library_location_id=location.id,
                path=str(path),
                file_size=path.stat().st_size,
                modified_at_ns=path.stat().st_mtime_ns,
                title=f"Track {index}",
                is_available=index != 1,
            )
            for index, path in enumerate(file_paths)
        ]
        session.add_all(tracks)
        session.flush()
        return tracks[0].id, tracks[1].id, tracks[2].id


@pytest.mark.ui
def test_main_window_restores_queue_without_starting_audio(
    qtbot,
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "meloreel.db"
    database = Database.from_path(database_path)
    database.initialize()
    first_id, unavailable_id, third_id = _seed_tracks(
        database,
        tmp_path / "music",
    )
    queue_service = PlaybackQueueStateService(database)
    queue_service.save(
        PlaybackQueueState(
            track_ids=(first_id, unavailable_id, third_id),
            order=(2, 0, 1),
            current_position=1,
            shuffle_enabled=True,
            shuffle_current_queue=True,
            repeat_mode=RepeatMode.ALL,
            position_ms=37_000,
        )
    )

    window = MainWindow(database_path, database=database)
    window.show()
    try:
        qtbot.waitUntil(lambda: window.vault_view.is_loaded, timeout=15000)
        queue = window.playback_controller.queue
        assert [track.id for track in queue.tracks] == [
            first_id,
            third_id,
        ]
        assert queue.order_indices == (1, 0)
        assert queue.current_order_position == 1
        assert queue.current_track.id == first_id
        assert queue.shuffle_enabled is True
        assert queue.repeat_mode is RepeatMode.ALL
        assert window.playback_controller.resume_position_ms == 37_000
        qtbot.waitUntil(
            lambda: _read_javascript(
                qtbot,
                window,
                'document.getElementById("transport-title").textContent',
            )
            == "Track 0",
            timeout=10000,
        )
        assert _read_javascript(
            qtbot, window, 'document.getElementById("transport-elapsed").textContent'
        ) == "0:37"
        assert window.playback_controller.player.source().isEmpty()
        assert (
            window.playback_controller.player.playbackState()
            == QMediaPlayer.PlaybackState.StoppedState
        )
        assert "2 queued track(s)" in _read_javascript(
            qtbot, window, 'document.getElementById("vault-toast-msg").textContent'
        )

        # Restoring the queue prunes unavailable tracks from the saved snapshot.
        saved = queue_service.load()
        assert saved.track_ids == (first_id, third_id)
        assert saved.order == (1, 0)
        assert saved.current_position == 1
        assert saved.position_ms == 37_000

        # Queue control changes are persisted through controller signals.
        window.playback_controller.set_shuffle(False)
        saved = queue_service.load()
        assert saved.shuffle_enabled is False
        assert saved.shuffle_current_queue is False
        assert saved.order == (0, 1)
        assert saved.current_position == 0
        assert saved.position_ms == 37_000

        window.playback_controller.cycle_repeat_mode()
        assert queue_service.load().repeat_mode is RepeatMode.ONE

        # Queue insertion follows the existing snapshot persistence path and
        # keeps the current track's resume checkpoint intact.
        window.playback_controller.enqueue_tracks(
            [window.playback_controller.queue.tracks[1]],
            play_next=True,
        )
        saved = queue_service.load()
        assert saved.track_ids == (first_id, third_id, third_id)
        assert saved.order == (0, 2, 1)
        assert saved.current_position == 0
        assert saved.position_ms == 37_000
    finally:
        window.close()
        database.close()


@pytest.mark.ui
def test_missing_current_queue_track_advances_to_next_available_entry(
    qtbot,
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "meloreel.db"
    database = Database.from_path(database_path)
    database.initialize()
    first_id, unavailable_id, third_id = _seed_tracks(
        database,
        tmp_path / "music",
    )
    PlaybackQueueStateService(database).save(
        PlaybackQueueState(
            track_ids=(first_id, unavailable_id, third_id),
            order=(1, 2, 0),
            current_position=0,
            shuffle_enabled=False,
            repeat_mode=RepeatMode.ONE,
        )
    )

    window = MainWindow(database_path, database=database)
    window.show()
    try:
        qtbot.waitUntil(lambda: window.vault_view.is_loaded, timeout=15000)
        queue = window.playback_controller.queue
        assert [track.id for track in queue.tracks] == [first_id, third_id]
        assert queue.order_indices == (1, 0)
        assert queue.current_order_position == 0
        assert queue.current_track.id == third_id
        assert window.playback_controller.resume_position_ms == 0
        assert queue.repeat_mode is RepeatMode.ONE
        qtbot.waitUntil(
            lambda: _read_javascript(
                qtbot,
                window,
                'document.getElementById("transport-title").textContent',
            )
            == "Track 2",
            timeout=10000,
        )
        assert window.playback_controller.player.source().isEmpty()
    finally:
        window.close()
        database.close()
