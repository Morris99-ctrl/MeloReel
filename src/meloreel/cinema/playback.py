"""Qt Multimedia controller for local movie playback."""

from __future__ import annotations

import logging
import math
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QWidget

logger = logging.getLogger("meloreel.cinema.playback")


class MoviePlaybackController(QObject):
    """Own one video-capable QMediaPlayer and expose UI-safe playback events."""

    movie_changed = Signal(object)
    playback_state_changed = Signal(str)
    position_changed = Signal("qlonglong")
    duration_changed = Signal("qlonglong")
    playback_rate_changed = Signal(float)
    pitch_compensation_changed = Signal(bool)
    audio_tracks_changed = Signal(object)
    subtitle_tracks_changed = Signal(object)
    media_loaded = Signal()
    finished = Signal()
    seeked = Signal("qlonglong")
    error_occurred = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(0.8)
        self.current_movie = None
        self._resume_position_ms = 0
        self._autoplay_after_load = True
        self._media_loaded_once = False
        self._resume_applied = False

        self.player.positionChanged.connect(self.position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.playbackRateChanged.connect(self.playback_rate_changed)
        self.player.pitchCompensationChanged.connect(self.pitch_compensation_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.errorOccurred.connect(self._on_error_occurred)
        self.player.tracksChanged.connect(self._emit_tracks)

    def set_video_output(self, widget: QWidget) -> None:
        self.player.setVideoOutput(widget)

    @property
    def duration_ms(self) -> int:
        return int(self.player.duration())

    @property
    def position_ms(self) -> int:
        return int(self.player.position())

    @property
    def playback_rate(self) -> float:
        return float(self.player.playbackRate())

    @property
    def audio_tracks(self) -> list:
        return list(self.player.audioTracks())

    @property
    def active_audio_track(self) -> int:
        return int(self.player.activeAudioTrack())

    @property
    def subtitle_tracks(self) -> list:
        return list(self.player.subtitleTracks())

    def load(
        self,
        movie: object,
        *,
        resume_position_seconds: float = 0.0,
        autoplay: bool = True,
    ) -> None:
        path = Path(movie.path).expanduser().resolve()
        self.player.stop()
        self.set_playback_rate(1.0)
        self.current_movie = movie
        self._resume_position_ms = max(0, int(float(resume_position_seconds) * 1000))
        self._autoplay_after_load = bool(autoplay)
        self._media_loaded_once = False
        self._resume_applied = False
        self.movie_changed.emit(movie)
        self.duration_changed.emit(0)
        self.position_changed.emit(0)
        if not path.is_file():
            self.player.setSource(QUrl())
            self.error_occurred.emit(f"This movie file is unavailable: {path}")
            return
        self.player.setSource(QUrl.fromLocalFile(str(path)))

    def play(self) -> None:
        if not self.player.source().isEmpty():
            self.player.play()

    def pause(self) -> None:
        self.player.pause()

    def toggle_play_pause(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.pause()
        else:
            self.play()

    def stop(self) -> None:
        self.player.stop()

    def seek(self, position_ms: int) -> None:
        if self.player.isSeekable():
            position = max(0, min(int(position_ms), self.player.duration()))
            self.player.setPosition(position)
            self.seeked.emit(position)

    def set_volume(self, percent: int) -> None:
        self.audio_output.setVolume(max(0, min(100, int(percent))) / 100.0)

    def pitch_compensation_availability(
        self,
    ) -> QMediaPlayer.PitchCompensationAvailability:
        return self.player.pitchCompensationAvailability()

    def pitch_compensation_enabled(self) -> bool:
        return bool(self.player.pitchCompensation())

    def set_pitch_compensation(self, enabled: bool) -> None:
        if not isinstance(enabled, bool):
            raise ValueError("Pitch compensation setting must be a boolean.")

        availability = self.pitch_compensation_availability()
        availability_type = QMediaPlayer.PitchCompensationAvailability
        if availability == availability_type.Unavailable and enabled:
            raise ValueError(
                "Pitch compensation is not supported by the active media backend."
            )
        if availability == availability_type.AlwaysOn and not enabled:
            raise ValueError(
                "Pitch compensation is always enabled by the active media backend."
            )
        if availability == availability_type.Available:
            self.player.setPitchCompensation(enabled)

    def set_playback_rate(self, rate: float) -> None:
        try:
            value = float(rate)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Playback rate must be a finite number between 0.25 and 4.0.") from exc
        if not math.isfinite(value) or not 0.25 <= value <= 4.0:
            raise ValueError("Playback rate must be between 0.25 and 4.0.")
        self.player.setPlaybackRate(value)

    def set_embedded_audio_track(self, index: int) -> None:
        tracks = self.audio_tracks
        if index < -1 or index >= len(tracks):
            raise ValueError("Audio track index is out of range.")
        self.player.setActiveAudioTrack(int(index))

    def set_embedded_subtitle(self, index: int) -> None:
        tracks = self.subtitle_tracks
        if index < -1 or index >= len(tracks):
            raise ValueError("Subtitle track index is out of range.")
        self.player.setActiveSubtitleTrack(int(index))

    def _emit_tracks(self) -> None:
        self.audio_tracks_changed.emit(self.audio_tracks)
        self.subtitle_tracks_changed.emit(self.subtitle_tracks)

    def _on_duration_changed(self, duration_ms: int) -> None:
        self.duration_changed.emit(int(duration_ms))
        self._apply_resume_position_if_ready()

    def _apply_resume_position_if_ready(self) -> None:
        if self._resume_applied or not self._media_loaded_once:
            return
        duration = int(self.player.duration())
        if duration <= 0:
            return
        self._resume_applied = True
        if self._resume_position_ms > 0:
            resume = min(self._resume_position_ms, max(0, duration - 3000))
            if resume >= 3000:
                self.player.setPosition(resume)

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.LoadedMedia and not self._media_loaded_once:
            self._media_loaded_once = True
            self.duration_changed.emit(int(self.player.duration()))
            self._apply_resume_position_if_ready()
            self._emit_tracks()
            self.media_loaded.emit()
            if self._autoplay_after_load:
                self.player.play()
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.finished.emit()

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            label = "playing"
        elif state == QMediaPlayer.PlaybackState.PausedState:
            label = "paused"
        else:
            label = "stopped"
        self.playback_state_changed.emit(label)

    def _on_error_occurred(self, _error: QMediaPlayer.Error, error_string: str) -> None:
        message = error_string.strip() or "The media backend could not play this movie file."
        logger.error("Movie playback error: %s", message)
        self.error_occurred.emit(message)

    def shutdown(self) -> None:
        self.player.stop()
        self.player.setSource(QUrl())
