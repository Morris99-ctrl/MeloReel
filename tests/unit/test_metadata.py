from __future__ import annotations

import struct
import sys
from pathlib import Path
from types import SimpleNamespace

from meloreel.music.metadata import (
    TinyTagMetadataExtractor,
    _estimate_mpeg_duration,
    _probe_iso_bmff_audio,
)


def _write_mpeg1_layer3(path: Path, *, frames: int, with_id3: bool = False) -> float:
    """Write a deterministic sequence of 128-kbps MPEG-1 Layer III frames."""

    header = bytes.fromhex("FF FB 90 00")  # MPEG-1, Layer III, 128 kbps, 44.1 kHz
    frame_length = (144 * 128_000) // 44_100
    frame = header + (b"\x00" * (frame_length - len(header)))
    prefix = b""
    if with_id3:
        prefix = b"ID3\x04\x00\x00\x00\x00\x00\x05cover"
    path.write_bytes(prefix + frame * frames)
    return frames * 1152 / 44_100


def _fake_tag_module(monkeypatch, *, duration: float = 3.0) -> None:
    tag = SimpleNamespace(
        title=None,
        artist=None,
        albumartist=None,
        album=None,
        genre=None,
        other={},
        year=None,
        duration=duration,
        track=None,
        disc=None,
        bitrate=128.0,
        samplerate=44_100,
        channels=2,
        codecs="MPEG 1 Layer 3",
        mime_type="audio/mpeg",
        is_lossless=False,
        comment=None,
        images=None,
    )

    class FakeTinyTag:
        @staticmethod
        def get(_filename: str, *, image: bool = False):
            assert image is True
            return tag

    monkeypatch.setitem(sys.modules, "tinytag", SimpleNamespace(TinyTag=FakeTinyTag))


def test_mpeg_frame_counter_finds_full_duration_after_id3_tag(tmp_path: Path) -> None:
    audio_file = tmp_path / "full-song.mp3"
    expected = _write_mpeg1_layer3(audio_file, frames=10_000, with_id3=True)

    actual = _estimate_mpeg_duration(audio_file)

    assert actual is not None
    assert abs(actual - expected) < 0.01
    assert actual > 250


def test_extractor_replaces_suspicious_tinytag_duration_with_frame_count(
    tmp_path: Path, monkeypatch
) -> None:
    audio_file = tmp_path / "Rudeboy - Reason With Me.mp3"
    expected = _write_mpeg1_layer3(audio_file, frames=10_000, with_id3=True)
    _fake_tag_module(monkeypatch, duration=3.0)

    metadata = TinyTagMetadataExtractor().extract(audio_file)

    assert abs(metadata.duration_seconds - expected) < 0.01
    assert metadata.artist == "Rudeboy"
    assert metadata.album_artist == "Rudeboy"
    assert metadata.title == "Reason With Me"


def test_embedded_tags_take_precedence_over_filename_fallback(
    tmp_path: Path, monkeypatch
) -> None:
    audio_file = tmp_path / "Filename Artist - Filename Title.mp3"
    _write_mpeg1_layer3(audio_file, frames=500)
    tag = SimpleNamespace(
        title="Embedded Title",
        artist="Embedded Artist",
        albumartist="Album Artist",
        album="Album",
        genre="R&B",
        other={},
        year="2024",
        duration=13.0,
        track="1",
        disc="1",
        bitrate=128.0,
        samplerate=44_100,
        channels=2,
        codecs="MPEG 1 Layer 3",
        mime_type="audio/mpeg",
        is_lossless=False,
        comment=None,
        images=None,
    )

    class FakeTinyTag:
        @staticmethod
        def get(_filename: str, *, image: bool = False):
            return tag

    monkeypatch.setitem(sys.modules, "tinytag", SimpleNamespace(TinyTag=FakeTinyTag))

    metadata = TinyTagMetadataExtractor().extract(audio_file)

    assert metadata.artist == "Embedded Artist"
    assert metadata.title == "Embedded Title"
    assert metadata.album_artist == "Album Artist"


def test_mpeg_frame_counter_handles_variable_bitrate_frames(tmp_path: Path) -> None:
    audio_file = tmp_path / "variable-bitrate.mp3"
    headers = [bytes.fromhex(value) for value in ("FF FB 80 00", "FF FB 90 00", "FF FB A0 00")]
    frames = []
    for header, bitrate_kbps in zip(headers, (112, 128, 160), strict=True):
        frame_length = (144 * bitrate_kbps * 1000) // 44_100
        frames.append(header + (b"\x00" * (frame_length - len(header))))
    frame_count = 3_000
    audio_file.write_bytes(b"".join(frames[index % len(frames)] for index in range(frame_count)))

    actual = _estimate_mpeg_duration(audio_file)

    expected = frame_count * 1152 / 44_100
    assert actual is not None
    assert abs(actual - expected) < 0.01


def _box(kind: bytes, payload: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def _write_dash_aac_fixture(path: Path, *, duration_seconds: float = 260.1795918367347) -> None:
    """Create a small ftyp/dash MP4 audio container with a real MP4 box hierarchy."""

    timescale = 44_100
    duration_units = round(duration_seconds * timescale)
    fullbox = b"\x00\x00\x00\x00"
    media_header = fullbox + struct.pack(">IIII", 0, 0, timescale, duration_units)
    movie_header = fullbox + struct.pack(">IIII", 0, 0, timescale, duration_units)
    handler = fullbox + struct.pack(">I", 0) + b"soun" + (b"\x00" * 12) + b"AudioHandler\x00"
    sample_description = fullbox + struct.pack(">I", 1) + struct.pack(">I4s", 8, b"mp4a")
    stbl = _box(b"stbl", _box(b"stsd", sample_description))
    minf = _box(b"minf", stbl)
    mdia = _box(b"mdia", _box(b"mdhd", media_header) + _box(b"hdlr", handler) + minf)
    trak = _box(b"trak", mdia)
    moov = _box(b"moov", _box(b"mvhd", movie_header) + trak)
    ftyp = _box(b"ftyp", b"dash\x00\x00\x00\x00iso6mp41")
    mdat = _box(b"mdat", b"AAC payload placeholder")
    path.write_bytes(ftyp + moov + mdat)


def test_iso_bmff_dash_audio_duration_is_detected_even_when_named_mp3(
    tmp_path: Path, monkeypatch
) -> None:
    audio_file = tmp_path / "Rudeboy - Reason With Me [Official Video].mp3"
    expected = 260.1795918367347
    _write_dash_aac_fixture(audio_file, duration_seconds=expected)
    _fake_tag_module(monkeypatch, duration=3.823)

    detected = _probe_iso_bmff_audio(audio_file)
    metadata = TinyTagMetadataExtractor().extract(audio_file)

    assert detected is not None
    assert detected.codec == "AAC"
    assert abs(detected.duration_seconds - expected) < 0.001
    assert abs(metadata.duration_seconds - expected) < 0.001
    assert metadata.codec == "AAC"
    assert metadata.mime_type == "audio/mp4"
    assert metadata.artist == "Rudeboy"
    assert metadata.title == "Reason With Me [Official Video]"


def test_iso_bmff_audio_v1_duration_is_supported(tmp_path: Path) -> None:
    # The common file uses version 0, but 64-bit version-1 mdhd/mvhd boxes
    # must also be supported for longer media and newer container writers.
    path = tmp_path / "version-one.mp3"
    timescale = 48_000
    duration_units = 900_000_000
    fullbox_v1 = b"\x01\x00\x00\x00"
    movie_header = (
        fullbox_v1
        + struct.pack(">QQIQ", 0, 0, timescale, duration_units)
    )
    media_header = (
        fullbox_v1
        + struct.pack(">QQIQ", 0, 0, timescale, duration_units)
    )
    handler = b"\x00\x00\x00\x00" + struct.pack(">I", 0) + b"soun" + (b"\x00" * 12)
    mdia = _box(b"mdia", _box(b"mdhd", media_header) + _box(b"hdlr", handler))
    trak = _box(b"trak", mdia)
    moov = _box(b"moov", _box(b"mvhd", movie_header) + trak)
    ftyp = _box(b"ftyp", b"isom\x00\x00\x02\x00isomiso2")
    path.write_bytes(ftyp + moov)

    info = _probe_iso_bmff_audio(path)

    assert info is not None
    assert info.duration_seconds == duration_units / timescale
