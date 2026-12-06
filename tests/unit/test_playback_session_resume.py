from pathlib import Path

from PySide6.QtMultimedia import QMediaPlayer

from meloreel.music.library import TrackListItem
from meloreel.music.playback import PlaybackController
from meloreel.music.queue import RepeatMode


def _track(path: Path) -> TrackListItem:
    return TrackListItem(
        id=1,
        title="Resume Track",
        artist="Test Artist",
        album="Test Album",
        genres="",
        duration_seconds=240.0,
        path=str(path),
        artwork_path=None,
        mime_type="audio/mpeg",
        codec="mp3",
    )


def test_restored_playback_keeps_checkpoint_without_autoplay(tmp_path: Path) -> None:
    media_path = tmp_path / "track.mp3"
    media_path.write_bytes(b"placeholder")
    controller = PlaybackController()
    try:
        controller.restore_queue(
            [_track(media_path)],
            (0,),
            0,
            shuffle_enabled=False,
            shuffle_current_queue=False,
            repeat_mode=RepeatMode.OFF,
            resume_position_ms=42_000,
        )
        assert controller.resume_position_ms == 42_000
        assert controller.player.source().isEmpty()
        assert controller.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState
    finally:
        controller.shutdown()


def test_play_uses_restored_checkpoint_only_after_user_action(tmp_path: Path) -> None:
    media_path = tmp_path / "track.mp3"
    media_path.write_bytes(b"placeholder")
    controller = PlaybackController()
    loaded: list[tuple[bool, int]] = []
    controller.restore_queue(
        [_track(media_path)],
        (0,),
        0,
        shuffle_enabled=False,
        shuffle_current_queue=False,
        repeat_mode=RepeatMode.OFF,
        resume_position_ms=51_000,
    )
    controller._load_current = lambda *, autoplay, start_position_ms=0: loaded.append(
        (autoplay, start_position_ms)
    )
    try:
        controller.play()
        assert loaded == [(True, 51_000)]
    finally:
        controller.shutdown()


def test_deferred_resume_clamps_checkpoint_to_track_duration() -> None:
    class FakePlayer:
        def __init__(self) -> None:
            self.positions: list[int] = []
            self.play_calls = 0

        def duration(self) -> int:
            return 60_000

        def isSeekable(self) -> bool:
            return True

        def setPosition(self, position: int) -> None:
            self.positions.append(position)

        def play(self) -> None:
            self.play_calls += 1

    controller = PlaybackController()
    original_player = controller.player
    fake = FakePlayer()
    controller.player = fake
    controller._pending_start_position_ms = 90_000
    try:
        controller._start_pending_resume()
        assert fake.positions == [59_000]
        assert fake.play_calls == 1
        assert controller.resume_position_ms == 59_000
        assert controller._pending_start_position_ms is None
    finally:
        controller.player = original_player
        controller.shutdown()
