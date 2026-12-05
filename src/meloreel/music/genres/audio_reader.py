"""Decode short audio excerpts for local genre inference."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class AudioSegmentReader(Protocol):
    def read_segments(
        self,
        path: Path,
        *,
        sample_rate: int = 48_000,
        segment_seconds: float = 10.0,
        max_segments: int = 3,
    ) -> list[object]: ...


class PyAVAudioSegmentReader:
    """Decode up to three 10-second mono excerpts without loading a whole track.

    PyAV identifies the real container from file contents, so AAC/MP4 media with a
    misleading `.mp3` extension is decoded correctly as well.
    """

    def read_segments(
        self,
        path: Path,
        *,
        sample_rate: int = 48_000,
        segment_seconds: float = 10.0,
        max_segments: int = 3,
    ) -> list[object]:
        try:
            import av
            import numpy as np
        except ImportError as exc:  # pragma: no cover - exercised via setup instructions
            raise RuntimeError(
                'Audio decoding dependencies are missing. Run: '
                'python -m pip install -e ".[dev,genre-ai]"'
            ) from exc

        try:
            container = av.open(str(path))
        except Exception as exc:
            raise ValueError(f"Could not open audio stream: {exc}") from exc

        with container:
            if not container.streams.audio:
                raise ValueError("The selected file has no audio stream.")
            stream = container.streams.audio[0]
            duration = self._duration_seconds(container, stream, av)
            starts = self._segment_starts(duration, segment_seconds, max_segments)
            segments: list[object] = []

            for start_seconds in starts:
                samples = self._decode_window(
                    container,
                    stream,
                    start_seconds=start_seconds,
                    segment_seconds=segment_seconds,
                    sample_rate=sample_rate,
                    av_module=av,
                    numpy_module=np,
                )
                if samples.size:
                    # CLAP's feature extractor pads excerpts shorter than ten seconds.
                    segments.append(np.asarray(samples, dtype=np.float32))

        if not segments:
            raise ValueError("No decodable audio samples were found in this file.")
        return segments

    @staticmethod
    def _duration_seconds(container, stream, av_module) -> float | None:
        if stream.duration is not None and stream.time_base is not None:
            duration = float(stream.duration * stream.time_base)
            if duration > 0:
                return duration
        if container.duration is not None:
            duration = float(container.duration) / float(av_module.time_base)
            if duration > 0:
                return duration
        return None

    @staticmethod
    def _segment_starts(
        duration: float | None,
        segment_seconds: float,
        max_segments: int,
    ) -> list[float]:
        if max_segments < 1:
            return []
        if duration is None or duration <= segment_seconds:
            return [0.0]
        latest = max(0.0, duration - segment_seconds)
        proposed = [0.0, max(0.0, (duration - segment_seconds) / 2.0), latest]
        starts: list[float] = []
        for value in proposed[:max_segments]:
            if not any(abs(value - existing) < 1.0 for existing in starts):
                starts.append(value)
        return starts

    @staticmethod
    def _decode_window(
        container,
        stream,
        *,
        start_seconds: float,
        segment_seconds: float,
        sample_rate: int,
        av_module,
        numpy_module,
    ):
        time_base = float(stream.time_base) if stream.time_base is not None else None
        if time_base is None or time_base <= 0:
            raise ValueError("The audio stream has no usable time base.")

        target_samples = int(segment_seconds * sample_rate)
        stream_start = int(stream.start_time or 0)
        stream_origin_seconds = stream_start * time_base
        offset = max(0, stream_start + int(start_seconds / time_base))
        try:
            container.seek(offset, stream=stream, backward=True, any_frame=False)
        except Exception:
            # A few containers do not support stream-based seeking. Decode from the
            # beginning and let timestamps discard the earlier frames.
            container.seek(0, stream=stream, backward=True, any_frame=False)

        resampler = av_module.AudioResampler(format="fltp", layout="mono", rate=sample_rate)
        chunks = []
        accumulated = 0
        target_end = start_seconds + segment_seconds

        window_complete = False
        for decoded_frame in container.decode(stream):
            converted_frames = resampler.resample(decoded_frame)
            for converted in converted_frames:
                if converted.pts is None or converted.time_base is None:
                    frame_start = start_seconds if accumulated == 0 else None
                else:
                    # Frame timestamps are on the media timeline. Classification windows
                    # are relative to the audio stream's first presentation timestamp.
                    frame_start = (
                        float(converted.pts * converted.time_base) - stream_origin_seconds
                    )
                if frame_start is None:
                    continue

                frame_samples = numpy_module.asarray(converted.to_ndarray(), dtype=numpy_module.float32).reshape(-1)
                frame_end = frame_start + (frame_samples.size / sample_rate)
                if frame_end <= start_seconds:
                    continue
                if frame_start >= target_end:
                    window_complete = True
                    break

                trim_left = max(0, int((start_seconds - frame_start) * sample_rate))
                usable = frame_samples[trim_left:]
                remaining = target_samples - accumulated
                if remaining <= 0:
                    break
                usable = usable[:remaining]
                if usable.size:
                    chunks.append(usable.copy())
                    accumulated += int(usable.size)
                if accumulated >= target_samples:
                    break
            if accumulated >= target_samples or window_complete:
                break

        if not chunks:
            return numpy_module.empty(0, dtype=numpy_module.float32)
        return numpy_module.concatenate(chunks).astype(numpy_module.float32, copy=False)
