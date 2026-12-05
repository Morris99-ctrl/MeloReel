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
