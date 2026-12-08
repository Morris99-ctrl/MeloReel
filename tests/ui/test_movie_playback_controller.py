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
def test_movie_playback_controller_validates_embedded_audio_track_selection(qtbot) -> None:
    controller = MoviePlaybackController()
    controller.set_embedded_audio_track(-1)
    assert controller.active_audio_track == -1
    with pytest.raises(ValueError, match="Audio track index is out of range"):
        controller.set_embedded_audio_track(0)
    controller.shutdown()


def test_movie_playback_controller_accepts_video_output_and_subtitle_off(qtbot) -> None:
    controller = MoviePlaybackController()
    video_widget = QVideoWidget()
    qtbot.addWidget(video_widget)
    controller.set_video_output(video_widget)
    controller.set_embedded_subtitle(-1)
    assert controller.player.activeSubtitleTrack() == -1
    controller.shutdown()



@pytest.mark.ui
def test_movie_playback_controller_sets_playback_rate(qtbot) -> None:
    controller = MoviePlaybackController()
    assert controller.playback_rate == pytest.approx(1.0)

    controller.set_playback_rate(1.5)
    assert controller.playback_rate == pytest.approx(1.5)

    controller.set_playback_rate(0.75)
    assert controller.playback_rate == pytest.approx(0.75)
    controller.shutdown()


@pytest.mark.parametrize(
    "rate",
    [0.0, -1.0, 4.01, float("inf"), float("-inf"), float("nan"), None, "fast"],
)
def test_movie_playback_controller_rejects_invalid_playback_rates(qtbot, rate) -> None:
    controller = MoviePlaybackController()
    with pytest.raises(ValueError, match="Playback rate"):
        controller.set_playback_rate(rate)
    controller.shutdown()



@pytest.mark.ui
def test_movie_playback_controller_exposes_pitch_compensation_capability(qtbot) -> None:
    controller = MoviePlaybackController()
    availability = controller.pitch_compensation_availability()
    supported_values = QMediaPlayer.PitchCompensationAvailability
    assert availability in (
        supported_values.AlwaysOn,
        supported_values.Available,
        supported_values.Unavailable,
    )
    assert isinstance(controller.pitch_compensation_enabled(), bool)
    controller.shutdown()


@pytest.mark.parametrize(
    ("availability", "enabled", "raises"),
    [
        (QMediaPlayer.PitchCompensationAvailability.Available, True, False),
        (QMediaPlayer.PitchCompensationAvailability.Available, False, False),
        (QMediaPlayer.PitchCompensationAvailability.AlwaysOn, True, False),
        (QMediaPlayer.PitchCompensationAvailability.AlwaysOn, False, True),
        (QMediaPlayer.PitchCompensationAvailability.Unavailable, True, True),
        (QMediaPlayer.PitchCompensationAvailability.Unavailable, False, False),
    ],
)
def test_movie_playback_controller_respects_backend_pitch_support(
    qtbot,
    monkeypatch,
    availability,
    enabled: bool,
    raises: bool,
) -> None:
    controller = MoviePlaybackController()
    monkeypatch.setattr(
        controller,
        "pitch_compensation_availability",
        lambda: availability,
    )
    if raises:
        with pytest.raises(ValueError, match="Pitch compensation"):
            controller.set_pitch_compensation(enabled)
    else:
        controller.set_pitch_compensation(enabled)
    controller.shutdown()


@pytest.mark.parametrize("value", [1, 0, None, "enabled"])
def test_movie_playback_controller_rejects_non_boolean_pitch_settings(
    qtbot,
    value,
) -> None:
    controller = MoviePlaybackController()
    with pytest.raises(ValueError, match="must be a boolean"):
        controller.set_pitch_compensation(value)
    controller.shutdown()
