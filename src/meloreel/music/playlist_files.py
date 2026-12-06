"""Read and write local M3U and M3U8 playlist files.

Only local filesystem entries are accepted. Network streams are reported as
skipped entries so importing a playlist never triggers network access.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Protocol
from urllib.parse import unquote, urlsplit


_SUPPORTED_SUFFIXES = {".m3u", ".m3u8"}
_WINDOWS_DRIVE_PATH = re.compile(r"^[A-Za-z]:[\\/]")


@dataclass(frozen=True, slots=True)
class PlaylistFileEntry:
    path: Path
    title: str | None = None
    duration_seconds: int | None = None


@dataclass(frozen=True, slots=True)
class PlaylistFileReadResult:
    entries: tuple[PlaylistFileEntry, ...]
    skipped_entries: tuple[str, ...]


class PlaylistExportItem(Protocol):
    path: str
    title: str
    artist: str
    duration_seconds: float | None


def read_playlist_file(source: Path) -> PlaylistFileReadResult:
    """Parse local path entries from an M3U or M3U8 file."""

    source = Path(source)
    _validate_playlist_suffix(source)
    try:
        content = source.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Playlist files must use UTF-8 encoding.") from exc

    entries: list[PlaylistFileEntry] = []
    skipped: list[str] = []
    pending_title: str | None = None
    pending_duration: int | None = None
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            if line.upper().startswith("#EXTINF:"):
                metadata = line.partition(":")[2]
                duration_text, separator, title = metadata.partition(",")
                try:
                    pending_duration = int(float(duration_text.strip()))
                except (TypeError, ValueError, OverflowError):
                    pending_duration = None
                pending_title = title.strip() if separator and title.strip() else None
            continue
        resolved = _resolve_local_entry(line, source.parent)
        if resolved is None:
            skipped.append(line)
            pending_title = None
            pending_duration = None
            continue
        entries.append(PlaylistFileEntry(resolved, pending_title, pending_duration))
        pending_title = None
        pending_duration = None
    return PlaylistFileReadResult(tuple(entries), tuple(skipped))


def write_playlist_file(destination: Path, tracks: Iterable[PlaylistExportItem]) -> int:
    """Atomically write an ordered UTF-8 M3U/M3U8 playlist with relative paths."""

    destination = Path(destination)
    _validate_playlist_suffix(destination)
    items = list(tracks)
    destination.parent.mkdir(parents=True, exist_ok=True)
    base_directory = destination.parent.resolve(strict=False)
    lines = ["#EXTM3U"]
    for track in items:
        media_path = Path(track.path)
        try:
            stored_path = os.path.relpath(str(media_path), start=str(base_directory))
        except ValueError:
            stored_path = str(media_path)
        if track.duration_seconds is None:
            duration = -1
        else:
            try:
                duration = max(0, int(float(track.duration_seconds)))
            except (TypeError, ValueError, OverflowError):
                duration = -1
        title = str(track.title).strip() or "Unknown Title"
        artist = str(track.artist).strip()
        label = f"{artist} - {title}" if artist else title
        label = label.replace("\r", " ").replace("\n", " ")
        lines.extend((f"#EXTINF:{duration},{label}", stored_path))
    content = "\n".join(lines) + "\n"
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, destination)
    except OSError:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise
    return len(items)


def _resolve_local_entry(value: str, base_directory: Path) -> Path | None:
    is_windows_drive = bool(_WINDOWS_DRIVE_PATH.match(value)) or value.startswith("\\\\")
    parsed = urlsplit(value) if not is_windows_drive else None
    if parsed is not None and parsed.scheme:
        if parsed.scheme.casefold() != "file":
            return None
        uri_path = unquote(parsed.path)
        if parsed.netloc and parsed.netloc.casefold() != "localhost":
            if os.name == "nt":
                candidate = Path(f"\\\\\\\\{parsed.netloc}{uri_path.replace('/', chr(92))}")
            else:
                candidate = Path(f"//{parsed.netloc}{uri_path}")
        else:
            if os.name == "nt" and re.match(r"^/[A-Za-z]:/", uri_path):
                uri_path = uri_path[1:]
            candidate = Path(uri_path)
    else:
        candidate = Path(value)
    if not candidate.is_absolute() and not is_windows_drive:
        candidate = base_directory / candidate
    try:
        return candidate.expanduser().resolve(strict=False)
    except (OSError, RuntimeError):
        return candidate.expanduser().absolute()


def _validate_playlist_suffix(path: Path) -> None:
    if path.suffix.casefold() not in _SUPPORTED_SUFFIXES:
        raise ValueError("Playlist files must use the .m3u or .m3u8 extension.")
