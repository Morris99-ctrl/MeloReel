"""Audio metadata extraction with content-based container duration probing."""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class AudioMetadata:
    title: str | None = None
    artist: str | None = None
    album_artist: str | None = None
    album: str | None = None
    genre: str | None = None
    year: str | None = None
    duration_seconds: float | None = None
    track_number: int | None = None
    disc_number: int | None = None
    bitrate_kbps: float | None = None
    sample_rate_hz: int | None = None
    channels: int | None = None
    codec: str | None = None
    mime_type: str | None = None
    is_lossless: bool | None = None
    comment: str | None = None
    artwork_bytes: bytes | None = None
    artwork_mime_type: str | None = None


METADATA_PIPELINE_VERSION = 3


class TinyTagMetadataExtractor:
    """Read common audio tags and embedded artwork without changing source files."""

    SUPPORTED_EXTENSIONS = frozenset({
        ".mp1", ".mp2", ".mp3", ".mp4", ".m4a", ".wav", ".wave", ".ogg",
        ".oga", ".opus", ".flac", ".wma", ".aif", ".aiff", ".aifc", ".asf",
    })

    @property
    def supported_extensions(self) -> frozenset[str]:
        return self.SUPPORTED_EXTENSIONS

    def extract(self, path: Path) -> AudioMetadata:
        """Parse one audio file. Errors are allowed to reach the scanner for reporting."""

        try:
            from tinytag import TinyTag
        except ImportError as exc:  # pragma: no cover - covered by installation smoke test
            raise RuntimeError(
                "TinyTag is not installed. Run: python -m pip install -e ."
            ) from exc

        tag = TinyTag.get(str(path), image=True)
        artwork = tag.images.any if getattr(tag, "images", None) is not None else None
        genre_values = [tag.genre] if tag.genre else []
        additional_genres = (getattr(tag, "other", None) or {}).get("genre", []) or []
        genre_values.extend(additional_genres)
        genre_text = "; ".join(
            str(value).strip() for value in genre_values if value and str(value).strip()
        ) or None

        # Detect the actual container from its bytes. Some sources label AAC/MP4 audio
        # with an .mp3 suffix; extension-based MPEG frame parsing is incorrect for those.
        iso_bmff_info = _probe_iso_bmff_audio(path)

        # A number of real-world audio files have useful filenames but incomplete tags.
        # Preserve embedded tags when present; only use the filename as a fallback.
        filename_artist, filename_title = _artist_title_from_filename(path.stem)
        embedded_artist = _clean(tag.artist)
        embedded_title = _clean(tag.title)
        resolved_artist = embedded_artist or filename_artist
        if embedded_title is None or embedded_title.casefold() == path.stem.casefold():
            resolved_title = filename_title or embedded_title or path.stem
        else:
            resolved_title = embedded_title

        return AudioMetadata(
            title=resolved_title,
            artist=resolved_artist,
            album_artist=_clean(tag.albumartist) or resolved_artist,
            album=_clean(tag.album),
            genre=_clean(genre_text),
            year=_clean(tag.year),
            duration_seconds=_resolved_duration(path, tag, iso_bmff_info=iso_bmff_info),
            track_number=_positive_int(tag.track),
            disc_number=_positive_int(tag.disc),
            bitrate_kbps=_positive_float(tag.bitrate),
            sample_rate_hz=_positive_int(tag.samplerate),
            channels=_positive_int(tag.channels),
            codec=(iso_bmff_info.codec if iso_bmff_info is not None else None)
            or _clean(getattr(tag, "codecs", None)),
            mime_type=("audio/mp4" if iso_bmff_info is not None else None)
            or _clean(getattr(tag, "mime_type", None)),
            is_lossless=getattr(tag, "is_lossless", None),
            comment=_clean(tag.comment),
            artwork_bytes=artwork.data if artwork is not None else None,
            artwork_mime_type=artwork.mime_type if artwork is not None else None,
        )


def _clean(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        value = value[0] if value else None
    if value is None:
        return None
    cleaned = " ".join(str(value).split()).strip()
    return cleaned or None


def _positive_float(value: object) -> float | None:
    try:
        result = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def _positive_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        # Some containers expose values such as "03/12".
        result = int(str(value).split("/", maxsplit=1)[0])
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


# MPEG audio bitrate tables in kbps. Index 0 is free-format and index 15 is invalid.
_MPEG1_BITRATES = {
    3: (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448, 0),
    2: (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384, 0),
    1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0),
}
_MPEG2_BITRATES = {
    3: (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256, 0),
    2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0),
    1: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0),
}
_BASE_SAMPLE_RATES = (44100, 48000, 32000)


def _artist_title_from_filename(stem: str) -> tuple[str | None, str | None]:
    """Return a conservative ``Artist - Title`` filename split, if present."""

    cleaned = re.sub(r"^\s*\d{1,3}\s*[._)-]\s*", "", stem).strip()
    if " - " not in cleaned:
        return None, None
    artist, title = cleaned.split(" - ", maxsplit=1)
    artist = " ".join(artist.replace("_", " ").split()).strip(" ._-")
    title = " ".join(title.replace("_", " ").split()).strip()
    if not artist or not title or artist.isdigit():
        return None, None
    return artist, title


@dataclass(frozen=True, slots=True)
class IsoBmffAudioInfo:
    """Audio information read from ISO Base Media File Format container boxes."""

    duration_seconds: float | None
    codec: str | None


@dataclass(frozen=True, slots=True)
class _IsoBmffBox:
    kind: bytes
    payload_start: int
    end: int


def _resolved_duration(
    path: Path,
    tag: object,
    *,
    iso_bmff_info: IsoBmffAudioInfo | None = None,
) -> float | None:
    """Resolve duration using the container signature before the filename suffix.

    A file named ``something.mp3`` may actually be an AAC stream in an MP4/DASH
    container. Its MP4 media-header duration must win over a parser's extension-led
    MP3 estimate. If a recognised MP4 container has no usable duration, return None
    instead of publishing a known-bad TinyTag value such as a few seconds.
    """

    if iso_bmff_info is not None:
        return iso_bmff_info.duration_seconds

    if path.suffix.casefold() in {".mp1", ".mp2", ".mp3"}:
        frame_duration = _estimate_mpeg_duration(path)
        if frame_duration is not None and frame_duration >= 1.0:
            return frame_duration

    return _positive_float(getattr(tag, "duration", None))


def _probe_iso_bmff_audio(path: Path) -> IsoBmffAudioInfo | None:
    """Inspect MP4/M4A/DASH boxes without relying on the file extension.

    Returns None when the file is not ISO-BMFF. For a recognised ISO-BMFF file,
    the result is returned even if duration metadata is absent, preventing an
    unrelated TinyTag value from being mistaken for a reliable duration.
    """

    try:
        file_size = path.stat().st_size
        if file_size < 16:
            return None
        with path.open("rb") as stream:
            top_level = _read_iso_bmff_boxes(stream, 0, file_size)
            # ISO-BMFF files normally begin with ftyp. Accept it among the first
            # few top-level boxes to tolerate a leading free/skip atom.
            if not any(box.kind == b"ftyp" for box in top_level[:4]):
                return None

            moov = next((box for box in top_level if box.kind == b"moov"), None)
            if moov is None:
                return IsoBmffAudioInfo(duration_seconds=None, codec=None)

            movie_duration: float | None = None
            audio_duration: float | None = None
            audio_track_found = False
            codec: str | None = None

            for child in _read_iso_bmff_boxes(stream, moov.payload_start, moov.end):
                if child.kind == b"mvhd":
                    movie_duration = _read_iso_bmff_duration(stream, child)
                elif child.kind == b"trak":
                    track_info = _read_iso_bmff_audio_track(stream, child)
                    if track_info is not None:
                        audio_track_found = True
                        track_duration, track_codec = track_info
                        if track_duration is not None:
                            audio_duration = track_duration
                        if track_codec:
                            codec = track_codec
                        if audio_duration is not None and codec:
                            break

            if not audio_track_found:
                return IsoBmffAudioInfo(duration_seconds=None, codec=None)

            return IsoBmffAudioInfo(
                duration_seconds=audio_duration or movie_duration,
                codec=codec,
            )
    except (OSError, ValueError, struct.error):
        return None


def _read_iso_bmff_boxes(stream, start: int, end: int) -> list[_IsoBmffBox]:
    """Read ISO-BMFF child box headers, validating all sizes against the parent."""

    boxes: list[_IsoBmffBox] = []
    position = start
    while position + 8 <= end:
        stream.seek(position)
        header = stream.read(8)
        if len(header) != 8:
            break
        size32, kind = struct.unpack(">I4s", header)
        header_size = 8

        if size32 == 1:
            extended = stream.read(8)
            if len(extended) != 8:
                break
            box_size = struct.unpack(">Q", extended)[0]
            header_size += 8
        elif size32 == 0:
            box_size = end - position
        else:
            box_size = size32

        if kind == b"uuid":
            header_size += 16

        if box_size < header_size:
            break
        box_end = position + box_size
        if box_end > end or box_end <= position:
            break

        boxes.append(
            _IsoBmffBox(
                kind=kind,
                payload_start=position + header_size,
                end=box_end,
            )
        )
        position = box_end
        if size32 == 0:
            break
    return boxes


def _read_iso_bmff_duration(stream, box: _IsoBmffBox) -> float | None:
    """Read an mvhd/mdhd full-box timescale and duration (versions 0 or 1)."""

    stream.seek(box.payload_start)
    payload = stream.read(32)
    if not payload:
        return None
    version = payload[0]

    if version == 0 and len(payload) >= 20:
        timescale = struct.unpack(">I", payload[12:16])[0]
        duration_units = struct.unpack(">I", payload[16:20])[0]
        if duration_units == 0xFFFFFFFF:
            return None
    elif version == 1 and len(payload) >= 32:
        timescale = struct.unpack(">I", payload[20:24])[0]
        duration_units = struct.unpack(">Q", payload[24:32])[0]
        if duration_units == 0xFFFFFFFFFFFFFFFF:
            return None
    else:
        return None

    if timescale <= 0 or duration_units <= 0:
        return None
    duration = duration_units / timescale
    return duration if 1.0 <= duration <= 12 * 60 * 60 else None


def _read_iso_bmff_audio_track(
    stream,
    trak: _IsoBmffBox,
) -> tuple[float | None, str | None] | None:
    """Return duration and codec for a track whose handler type is ``soun``."""

    track_children = _read_iso_bmff_boxes(stream, trak.payload_start, trak.end)
    mdia = next((box for box in track_children if box.kind == b"mdia"), None)
    if mdia is None:
        return None

    media_children = _read_iso_bmff_boxes(stream, mdia.payload_start, mdia.end)
    handler = next((box for box in media_children if box.kind == b"hdlr"), None)
    if handler is None:
        return None

    stream.seek(handler.payload_start)
    handler_payload = stream.read(12)
    if len(handler_payload) < 12 or handler_payload[8:12] != b"soun":
        return None

    mdhd = next((box for box in media_children if box.kind == b"mdhd"), None)
    duration = _read_iso_bmff_duration(stream, mdhd) if mdhd is not None else None

    codec: str | None = None
    minf = next((box for box in media_children if box.kind == b"minf"), None)
    if minf is not None:
        minf_children = _read_iso_bmff_boxes(stream, minf.payload_start, minf.end)
        stbl = next((box for box in minf_children if box.kind == b"stbl"), None)
        if stbl is not None:
            stbl_children = _read_iso_bmff_boxes(stream, stbl.payload_start, stbl.end)
            stsd = next((box for box in stbl_children if box.kind == b"stsd"), None)
            if stsd is not None:
                stream.seek(stsd.payload_start)
                sample_description = stream.read(16)
                if len(sample_description) >= 16:
                    sample_entry = sample_description[12:16]
                    codec = {
                        b"mp4a": "AAC",
                        b"alac": "ALAC",
                        b"ac-3": "AC-3",
                        b"ec-3": "E-AC-3",
                        b"Opus": "Opus",
                    }.get(sample_entry, sample_entry.decode("ascii", errors="ignore") or None)

    return duration, codec


def _estimate_mpeg_duration(path: Path) -> float | None:
    """Count MPEG audio frames and derive duration from samples and sample rates."""

    try:
        file_size = path.stat().st_size
        with path.open("rb") as stream:
            audio_start = _mpeg_audio_start(stream, file_size)
            if audio_start is None:
                return None

            position = audio_start
            total_duration = 0.0
            frame_count = 0
            while position + 4 <= file_size:
                stream.seek(position)
                header_bytes = stream.read(4)
                frame = _parse_mpeg_header(header_bytes)
                if frame is None:
                    break
                frame_length, sample_count, sample_rate = frame
                if frame_length < 4 or position + frame_length > file_size:
                    break
                total_duration += sample_count / sample_rate
                frame_count += 1
                position += frame_length

            if frame_count < 10 or total_duration <= 0:
                return None
            duration = total_duration
            return duration if 1.0 <= duration <= 60 * 60 * 12 else None
    except (OSError, ValueError):
        return None


def _mpeg_audio_start(stream, file_size: int) -> int | None:
    """Skip an ID3v2 header and locate two consecutive MPEG frames."""

    stream.seek(0)
    header = stream.read(10)
    offset = 0
    if len(header) >= 10 and header[:3] == b"ID3":
        # ID3 tag sizes are stored as four 7-bit (synchsafe) bytes.
        tag_size_bytes = header[6:10]
        if any(value & 0x80 for value in tag_size_bytes):
            return None
        tag_size = (
            (tag_size_bytes[0] << 21)
            | (tag_size_bytes[1] << 14)
            | (tag_size_bytes[2] << 7)
            | tag_size_bytes[3]
        )
        offset = 10 + tag_size + (10 if header[5] & 0x10 else 0)

    # Search a bounded prefix for the first plausible frame. Requiring a second
    # compatible header avoids mistaking random tag/image bytes for an MPEG frame.
    search_end = min(max(file_size - 8, 0), offset + 1024 * 1024)
    # The common case is an MPEG frame immediately after the ID3v2 header.
    stream.seek(offset)
    first_at_offset = _parse_mpeg_header(stream.read(4))
    if first_at_offset is not None:
        next_position = offset + first_at_offset[0]
        if next_position + 4 <= file_size:
            stream.seek(next_position)
            second_at_offset = _parse_mpeg_header(stream.read(4))
            if second_at_offset is not None and second_at_offset[2] == first_at_offset[2]:
                return offset

    for candidate in range(offset, search_end):
        stream.seek(candidate)
        first = _parse_mpeg_header(stream.read(4))
        if first is None:
            continue
        next_position = candidate + first[0]
        if next_position + 4 > file_size:
            continue
        stream.seek(next_position)
        second = _parse_mpeg_header(stream.read(4))
        if second is None or second[2] != first[2]:
            continue
        # Avoid a false sync from a matching header embedded in an ID3 payload.
        return candidate
    return None


def _parse_mpeg_header(header: bytes) -> tuple[int, int, int] | None:
    """Return (frame_length_bytes, samples_per_frame, sample_rate_hz)."""

    if len(header) != 4:
        return None
    value = int.from_bytes(header, "big")
    if (value & 0xFFE00000) != 0xFFE00000:
        return None

    version = (value >> 19) & 0b11  # 3=MPEG1, 2=MPEG2, 0=MPEG2.5
    layer = (value >> 17) & 0b11   # 3=I, 2=II, 1=III
    bitrate_index = (value >> 12) & 0b1111
    sample_rate_index = (value >> 10) & 0b11
    padding = (value >> 9) & 1
    if version == 1 or layer == 0 or sample_rate_index == 3 or bitrate_index in (0, 15):
        return None

    table = _MPEG1_BITRATES if version == 3 else _MPEG2_BITRATES
    bitrate_kbps = table[layer][bitrate_index]
    if bitrate_kbps <= 0:
        return None

    sample_rate = _BASE_SAMPLE_RATES[sample_rate_index]
    if version == 2:
        sample_rate //= 2
    elif version == 0:
        sample_rate //= 4

    if layer == 3:  # Layer I
        samples_per_frame = 384
        frame_length = ((12 * bitrate_kbps * 1000) // sample_rate + padding) * 4
    elif layer == 2:  # Layer II
        samples_per_frame = 1152
        frame_length = (144 * bitrate_kbps * 1000) // sample_rate + padding
    else:  # Layer III
        samples_per_frame = 1152 if version == 3 else 576
        coefficient = 144 if version == 3 else 72
        frame_length = (coefficient * bitrate_kbps * 1000) // sample_rate + padding

    return frame_length, samples_per_frame, sample_rate
