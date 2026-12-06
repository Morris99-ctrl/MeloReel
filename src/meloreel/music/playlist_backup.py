"""Versioned, integrity-checked backups for local MeloReel playlists."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable


BACKUP_FORMAT = "meloreel.playlist-backup"
BACKUP_VERSION = 1


@dataclass(frozen=True, slots=True)
class PlaylistBackupTrack:
    path: str
    title: str
    artist: str
    album: str
    duration_seconds: float | None
    is_available: bool


@dataclass(frozen=True, slots=True)
class PlaylistBackupPlaylist:
    name: str
    description: str | None
    tracks: tuple[PlaylistBackupTrack, ...]


@dataclass(frozen=True, slots=True)
class PlaylistBackupDocument:
    created_at_utc: str
    playlists: tuple[PlaylistBackupPlaylist, ...]


@dataclass(frozen=True, slots=True)
class PlaylistBackupWriteSummary:
    playlist_count: int
    track_count: int


def write_playlist_backup(
    destination: Path,
    playlists: Iterable[PlaylistBackupPlaylist],
) -> PlaylistBackupWriteSummary:
    """Write a complete playlist snapshot using an atomic UTF-8 JSON replacement."""

    destination = Path(destination)
    playlist_items = tuple(playlists)
    _validate_playlist_collection(playlist_items)

    payload = {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "playlists": [
            {
                "name": playlist.name,
                "description": playlist.description,
                "tracks": [
                    {
                        "path": track.path,
                        "title": track.title,
                        "artist": track.artist,
                        "album": track.album,
                        "duration_seconds": track.duration_seconds,
                        "is_available": track.is_available,
                    }
                    for track in playlist.tracks
                ],
            }
            for playlist in playlist_items
        ],
    }
    document = dict(payload)
    document["checksum_sha256"] = _checksum(payload)
    encoded = (
        json.dumps(
            document,
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, destination)
    except OSError:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise

    return PlaylistBackupWriteSummary(
        playlist_count=len(playlist_items),
        track_count=sum(len(playlist.tracks) for playlist in playlist_items),
    )


def read_playlist_backup(source: Path) -> PlaylistBackupDocument:
    """Read and fully validate a backup before a caller changes the database."""

    source = Path(source)
    try:
        raw_text = source.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Playlist backups must use UTF-8 encoding.") from exc

    try:
        document = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError("The selected file is not valid playlist backup JSON.") from exc

    if not isinstance(document, dict):
        raise ValueError("Playlist backup must contain a JSON object.")
    expected_keys = {
        "format",
        "version",
        "created_at_utc",
        "playlists",
        "checksum_sha256",
    }
    if set(document) != expected_keys:
        raise ValueError("Playlist backup is missing required fields or contains unknown fields.")
    if document["format"] != BACKUP_FORMAT:
        raise ValueError("The selected file is not a MeloReel playlist backup.")
    if type(document["version"]) is not int or document["version"] != BACKUP_VERSION:
        raise ValueError(
            f"Unsupported playlist backup version: {document['version']!r}."
        )

    checksum = document["checksum_sha256"]
    if not isinstance(checksum, str) or len(checksum) != 64:
        raise ValueError("Playlist backup checksum is missing or invalid.")
    payload = {key: document[key] for key in expected_keys if key != "checksum_sha256"}
    if not hmac.compare_digest(checksum, _checksum(payload)):
        raise ValueError("Playlist backup integrity check failed. The file may be damaged.")

    created_at = document["created_at_utc"]
    if not isinstance(created_at, str):
        raise ValueError("Playlist backup timestamp is invalid.")
    try:
        parsed_timestamp = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Playlist backup timestamp is invalid.") from exc
    if parsed_timestamp.tzinfo is None:
        raise ValueError("Playlist backup timestamp must include a timezone.")

    raw_playlists = document["playlists"]
    if not isinstance(raw_playlists, list):
        raise ValueError("Playlist backup collection must be a list.")

    playlists: list[PlaylistBackupPlaylist] = []
    for index, raw_playlist in enumerate(raw_playlists):
        playlists.append(_parse_playlist(raw_playlist, index))
    _validate_playlist_collection(tuple(playlists))

    return PlaylistBackupDocument(
        created_at_utc=created_at,
        playlists=tuple(playlists),
    )


def _parse_playlist(value: object, index: int) -> PlaylistBackupPlaylist:
    if not isinstance(value, dict) or set(value) != {"name", "description", "tracks"}:
        raise ValueError(f"Playlist entry {index + 1} has an invalid structure.")

    name = value["name"]
    description = value["description"]
    tracks_value = value["tracks"]
    if not isinstance(name, str) or not name.strip() or len(name) > 160:
        raise ValueError(f"Playlist entry {index + 1} has an invalid name.")
    if description is not None and not isinstance(description, str):
        raise ValueError(f"Playlist {name!r} has an invalid description.")
    if not isinstance(tracks_value, list):
        raise ValueError(f"Playlist {name!r} tracks must be a list.")

    tracks: list[PlaylistBackupTrack] = []
    track_keys = {
        "path",
        "title",
        "artist",
        "album",
        "duration_seconds",
        "is_available",
    }
    for track_index, raw_track in enumerate(tracks_value):
        if not isinstance(raw_track, dict) or set(raw_track) != track_keys:
            raise ValueError(
                f"Track {track_index + 1} in playlist {name!r} has an invalid structure."
            )

        path = raw_track["path"]
        title = raw_track["title"]
        artist = raw_track["artist"]
        album = raw_track["album"]
        duration = raw_track["duration_seconds"]
        available = raw_track["is_available"]
        if (
            not isinstance(path, str)
            or not path.strip()
            or len(path) > 4096
            or "\x00" in path
        ):
            raise ValueError(f"Track {track_index + 1} in playlist {name!r} has an invalid path.")
        if not all(isinstance(item, str) for item in (title, artist, album)):
            raise ValueError(f"Track {track_index + 1} in playlist {name!r} has invalid metadata.")
        if duration is not None:
            if isinstance(duration, bool) or not isinstance(duration, (int, float)):
                raise ValueError(f"Track {track_index + 1} in playlist {name!r} has invalid duration.")
            if not math.isfinite(float(duration)) or duration < 0:
                raise ValueError(f"Track {track_index + 1} in playlist {name!r} has invalid duration.")
        if not isinstance(available, bool):
            raise ValueError(f"Track {track_index + 1} in playlist {name!r} has invalid availability.")

        tracks.append(
            PlaylistBackupTrack(
                path=path,
                title=title,
                artist=artist,
                album=album,
                duration_seconds=float(duration) if duration is not None else None,
                is_available=available,
            )
        )

    return PlaylistBackupPlaylist(
        name=name,
        description=description,
        tracks=tuple(tracks),
    )


def _validate_playlist_collection(
    playlists: tuple[PlaylistBackupPlaylist, ...],
) -> None:
    seen_names: set[str] = set()
    for playlist in playlists:
        if not isinstance(playlist, PlaylistBackupPlaylist):
            raise ValueError("Playlist backup contains an unsupported playlist entry.")
        if not isinstance(playlist.name, str) or not playlist.name.strip() or len(playlist.name) > 160:
            raise ValueError("Playlist backup contains an invalid playlist name.")
        name_key = " ".join(playlist.name.split()).casefold()
        if name_key in seen_names:
            raise ValueError(f"Playlist backup contains duplicate name {playlist.name!r}.")
        seen_names.add(name_key)
        if playlist.description is not None and not isinstance(playlist.description, str):
            raise ValueError(f"Playlist {playlist.name!r} has an invalid description.")
        for track in playlist.tracks:
            if not isinstance(track, PlaylistBackupTrack):
                raise ValueError(f"Playlist {playlist.name!r} contains an invalid track entry.")
            if (
                not isinstance(track.path, str)
                or not track.path.strip()
                or len(track.path) > 4096
                or "\x00" in track.path
            ):
                raise ValueError(f"Playlist {playlist.name!r} contains an invalid track path.")
            if not all(
                isinstance(item, str)
                for item in (track.title, track.artist, track.album)
            ):
                raise ValueError(f"Playlist {playlist.name!r} contains invalid track metadata.")
            if track.duration_seconds is not None:
                if (
                    isinstance(track.duration_seconds, bool)
                    or not isinstance(track.duration_seconds, (int, float))
                    or not math.isfinite(float(track.duration_seconds))
                    or track.duration_seconds < 0
                ):
                    raise ValueError(f"Playlist {playlist.name!r} contains an invalid track duration.")
            if not isinstance(track.is_available, bool):
                raise ValueError(f"Playlist {playlist.name!r} contains invalid track availability.")


def _checksum(payload: dict[str, object]) -> str:
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()
