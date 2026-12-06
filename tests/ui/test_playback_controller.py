from __future__ import annotations

import pytest
from PySide6.QtTest import QSignalSpy

from meloreel.music.playback import PlaybackController


@pytest.mark.ui
def test_playback_controller_uses_64_bit_position_and_duration_signals(qtbot) -> None:
    controller = PlaybackController()
    try:
        # Construction itself verifies the connection to QMediaPlayer's
        # positionChanged(qlonglong) and durationChanged(qlonglong) signals.
        meta_object = controller.metaObject()
        assert meta_object.indexOfSignal("position_changed(qlonglong)") >= 0
        assert meta_object.indexOfSignal("duration_changed(qlonglong)") >= 0
        assert meta_object.indexOfSignal("seeked(qlonglong)") >= 0
        assert meta_object.indexOfSignal("track_finished()") >= 0
        assert meta_object.indexOfSignal("track_changing()") >= 0

        position_spy = QSignalSpy(controller.position_changed)
        duration_spy = QSignalSpy(controller.duration_changed)
        controller.position_changed.emit(3_600_000)
        controller.duration_changed.emit(7_200_000)

        assert position_spy.count() == 1
        assert position_spy.at(0)[0] == 3_600_000
        assert duration_spy.count() == 1
        assert duration_spy.at(0)[0] == 7_200_000
    finally:
        controller.shutdown()


@pytest.mark.ui
def test_playback_controller_queue_edits_preserve_and_reload_current_track(
    qtbot,
) -> None:
    from meloreel.music.library import TrackListItem

    controller = PlaybackController()
    tracks = [
        TrackListItem(
            id=index,
            title=f"Track {index}",
            artist="Test Artist",
            album="Test Album",
            genres="",
            duration_seconds=180.0,
            path=f"C:/Music/{index}.mp3",
            artwork_path=None,
            mime_type="audio/mpeg",
            codec="mp3",
        )
        for index in range(1, 4)
    ]
    controller.queue.set_tracks(tracks, start_index=1)
    loaded: list[tuple[int, bool]] = []
    controller._load_current = lambda *, autoplay: loaded.append((
        controller.current_track.id,
        autoplay,
    ))

    try:
        controller.move_queue_item(2, 0)
        assert [track.id for track in controller.queue.ordered_tracks] == [3, 1, 2]
        assert controller.current_track.id == 2
        assert loaded == []

        # Removing an item before the current row must not reload or interrupt it.
        controller.remove_queue_item(1)
        assert [track.id for track in controller.queue.ordered_tracks] == [3, 2]
        assert controller.current_track.id == 2
        assert loaded == []

        # Removing the current track selects the previous final row and leaves
        # playback paused/stopped rather than unexpectedly starting another file.
        controller.remove_queue_item(1)
        assert [track.id for track in controller.queue.ordered_tracks] == [3]
        assert controller.current_track.id == 3
        assert loaded == [(3, False)]
    finally:
        controller.shutdown()



@pytest.mark.ui
def test_enqueue_tracks_preserves_current_media_checkpoint_and_queue_state(qtbot) -> None:
    from meloreel.music.library import TrackListItem

    controller = PlaybackController()
    tracks = [
        TrackListItem(
            id=index,
            title=f"Track {index}",
            artist="Test Artist",
            album="Test Album",
            genres="",
            duration_seconds=180.0,
            path=f"C:/Music/{index}.mp3",
            artwork_path=None,
            mime_type="audio/mpeg",
            codec="mp3",
        )
        for index in range(1, 6)
    ]
    controller.queue.set_tracks(tracks[:3], start_index=1)
    controller._resume_position_ms = 73_000
    loaded: list[bool] = []
    controller._load_current = lambda *, autoplay: loaded.append(autoplay)
    queue_spy = QSignalSpy(controller.queue_changed)

    try:
        assert controller.enqueue_tracks([tracks[3]], play_next=True) == 1
        assert [track.id for track in controller.queue.ordered_tracks] == [1, 2, 4, 3]
        assert controller.current_track.id == 2
        assert controller.resume_position_ms == 73_000
        assert loaded == []

        assert controller.enqueue_tracks([tracks[4]], play_next=False) == 1
        assert [track.id for track in controller.queue.ordered_tracks] == [1, 2, 4, 3, 5]
        assert controller.current_track.id == 2
        assert controller.resume_position_ms == 73_000
        assert loaded == []
        assert queue_spy.count() == 2
    finally:
        controller.shutdown()


@pytest.mark.ui
def test_enqueue_into_empty_queue_loads_without_autoplay_unless_play_next(qtbot) -> None:
    from meloreel.music.library import TrackListItem

    controller = PlaybackController()
    tracks = [
        TrackListItem(
            id=index,
            title=f"Track {index}",
            artist="Test Artist",
            album="Test Album",
            genres="",
            duration_seconds=180.0,
            path=f"C:/Music/{index}.mp3",
            artwork_path=None,
            mime_type="audio/mpeg",
            codec="mp3",
        )
        for index in range(1, 3)
    ]
    loaded: list[bool] = []
    controller._load_current = lambda *, autoplay: loaded.append(autoplay)

    try:
        assert controller.enqueue_tracks([tracks[0]]) == 1
        assert controller.current_track.id == 1
        assert loaded == [False]

        controller.clear_queue()
        assert controller.enqueue_tracks([tracks[1]], play_next=True) == 1
        assert controller.current_track.id == 2
        assert loaded == [False, True]
        assert controller.enqueue_tracks([]) == 0
        assert loaded == [False, True]
    finally:
        controller.shutdown()
