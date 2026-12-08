"""Small, dependency-free SubRip (.srt) parser and timed cue lookup."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path

_MAX_SUBTITLE_BYTES = 10 * 1024 * 1024
_TIMESTAMP = re.compile(
    r"(?P<hours>\d{1,2}):(?P<minutes>\d{2}):(?P<seconds>\d{2})[,.](?P<millis>\d{1,3})"
)


@dataclass(frozen=True, slots=True)
class SubtitleCue:
    start_ms: int
    end_ms: int
    text: str


def parse_srt(path: Path) -> tuple[SubtitleCue, ...]:
    """Parse an SRT file with a size limit; malformed blocks are ignored."""
    size = path.stat().st_size
    if size > _MAX_SUBTITLE_BYTES:
        raise ValueError("Subtitle file exceeds the 10 MB safety limit.")
    raw = path.read_bytes()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("cp1252", errors="replace")

    cues: list[SubtitleCue] = []
    blocks = re.split(r"\r?\n\s*\r?\n", content.strip())
    for block in blocks:
        lines = block.splitlines()
        timestamp_index = next(
            (index for index, line in enumerate(lines) if "-->" in line), None
        )
        if timestamp_index is None:
            continue
        left, right = lines[timestamp_index].split("-->", maxsplit=1)
        start = _timestamp_to_ms(left.strip())
        end = _timestamp_to_ms(right.strip().split()[0])
        if start is None or end is None or end <= start:
            continue
        text_lines = [line.strip() for line in lines[timestamp_index + 1:] if line.strip()]
        if not text_lines:
            continue
        # Keep basic emphasis tags but escape every other HTML construct.
        cue_text = "\n".join(text_lines)
        cue_text = _escape_preserving_basic_tags(cue_text)
        cues.append(SubtitleCue(start_ms=start, end_ms=end, text=cue_text))

    cues.sort(key=lambda cue: (cue.start_ms, cue.end_ms))
    return tuple(cues)


def active_subtitle_text(
    cues: tuple[SubtitleCue, ...],
    position_ms: int,
    *,
    offset_ms: int = 0,
) -> str:
    """Return the active cue, applying a positive delay or negative advance."""
    media_position = max(0, int(position_ms))
    effective_position = media_position - int(offset_ms)
    if effective_position < 0:
        return ""

    # Movie subtitles are small enough for a short linear scan; stop as soon as
    # the next cue is ahead of the playhead.
    for cue in cues:
        if cue.start_ms <= effective_position < cue.end_ms:
            return cue.text
        if cue.start_ms > effective_position:
            break
    return ""


def _timestamp_to_ms(value: str) -> int | None:
    match = _TIMESTAMP.search(value)
    if not match:
        return None
    hours = int(match.group("hours"))
    minutes = int(match.group("minutes"))
    seconds = int(match.group("seconds"))
    milliseconds = int(match.group("millis").ljust(3, "0")[:3])
    return (((hours * 60) + minutes) * 60 + seconds) * 1000 + milliseconds


def _escape_preserving_basic_tags(value: str) -> str:
    """Escape subtitle markup while retaining only attribute-free emphasis tags."""
    safe_tags: dict[str, str] = {}

    def preserve_tag(match: re.Match[str]) -> str:
        token = f"__SAFE_TAG_{len(safe_tags)}__"
        safe_tags[token] = match.group(0).lower()
        return token

    value = re.sub(r"</?(?:i|b|u|s)>", preserve_tag, value, flags=re.IGNORECASE)
    value = re.sub(r"<[^>]*>", "", value)
    escaped = html.escape(value).replace("\n", "<br>")
    for token, tag in safe_tags.items():
        escaped = escaped.replace(token, tag)
    return escaped
