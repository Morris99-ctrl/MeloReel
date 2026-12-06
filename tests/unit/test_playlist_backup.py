from __future__ import annotations

import json
from pathlib import Path

import pytest

from meloreel.music.playlist_backup import (
    PlaylistBackupPlaylist,
    PlaylistBackupTrack,
    read_playlist_backup,
    write_playlist_backup,
)


def _sample_playlists() -> tuple[PlaylistBackupPlaylist, ...]:
    return (
        PlaylistBackupPlaylist(
            name="Night Drive",
            description="Synths, rain and empty roads.",
            tracks=(
                PlaylistBackupTrack(
                    path=r"C:\Music\Björk\Jóga.mp3",
                    title="Jóga",
                    artist="Björk",
                    album="Homogenic",
                    duration_seconds=226.5,
                    is_available=True,
                ),
                PlaylistBackupTrack(
                    path=r"C:\Music\Missing Track.flac",
                    title="Missing Track",
                    artist="Unknown Artist",
                    album="Unknown Album",
                    duration_seconds=None,
                    is_available=False,
                ),
            ),
        ),
    )


def test_playlist_backup_round_trips_unicode_descriptions_order_and_availability(
    tmp_path: Path,
) -> None:
    destination = tmp_path / "backups" / "library.melo.json"

    summary = write_playlist_backup(destination, _sample_playlists())
    restored = read_playlist_backup(destination)

    assert summary.playlist_count == 1
    assert summary.track_count == 2
    assert restored.playlists == _sample_playlists()
    assert restored.created_at_utc.endswith("+00:00")


def test_playlist_backup_checksum_rejects_modified_content(tmp_path: Path) -> None:
    destination = tmp_path / "library.melo.json"
    write_playlist_backup(destination, _sample_playlists())
    document = json.loads(destination.read_text(encoding="utf-8"))
    document["playlists"][0]["name"] = "Changed Without Recalculating Checksum"
    destination.write_text(
        json.dumps(document, ensure_ascii=False),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="integrity check failed"):
        read_playlist_backup(destination)


def test_playlist_backup_rejects_unsupported_versions_before_import(tmp_path: Path) -> None:
    destination = tmp_path / "future.melo.json"
    write_playlist_backup(destination, _sample_playlists())
    document = json.loads(destination.read_text(encoding="utf-8"))
    document["version"] = 99
    destination.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ValueError, match="Unsupported playlist backup version"):
        read_playlist_backup(destination)


def test_playlist_backup_rejects_invalid_json_and_invalid_track_metadata(
    tmp_path: Path,
) -> None:
    destination = tmp_path / "invalid.melo.json"
    destination.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="valid playlist backup JSON"):
        read_playlist_backup(destination)

    destination.write_bytes(b"\xff\xfe")
    with pytest.raises(ValueError, match="UTF-8"):
        read_playlist_backup(destination)


def test_playlist_backup_replaces_existing_file_atomically(tmp_path: Path) -> None:
    destination = tmp_path / "library.melo.json"
    write_playlist_backup(destination, _sample_playlists())
    replacement = (
        PlaylistBackupPlaylist(
            name="Empty",
            description=None,
            tracks=(),
        ),
    )

    summary = write_playlist_backup(destination, replacement)

    assert summary.playlist_count == 1
    assert summary.track_count == 0
    assert [item.name for item in read_playlist_backup(destination).playlists] == ["Empty"]
    assert list(tmp_path.glob("*.tmp")) == []
    assert list(tmp_path.glob(".*.tmp")) == []
