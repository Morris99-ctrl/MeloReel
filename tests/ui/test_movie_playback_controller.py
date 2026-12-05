import pytest

from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget

from meloreel.cinema.playback import MoviePlaybackController


@pytest.mark.ui
def test_movie_playback_controller_registers_64_bit_time_signals(qtbot) -> None:
    controller = MoviePlaybackController()
    meta_object = controller.metaObject()
    assert meta_object.indexOfSignal("position_changed(qlonglong)") >= 0
    assert meta_object.indexOfSignal("duration_changed(qlonglong)") >= 0
    controller.shutdown()


@pytest.mark.ui
def test_movie_playback_controller_accepts_video_output_and_subtitle_off(qtbot) -> None:
    controller = MoviePlaybackController()
    video_widget = QVideoWidget()
    qtbot.addWidget(video_widget)
    controller.set_video_output(video_widget)
    controller.set_embedded_subtitle(-1)
    assert controller.player.activeSubtitleTrack() == -1
    controller.shutdown()
