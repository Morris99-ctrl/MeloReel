from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from meloreel.music.playlist_files import read_playlist_file, write_playlist_file


@dataclass(frozen=True)
class ExportTrack:
    path: str
    title: str
    artist: str
    duration_seconds: float | None


def test_read_m3u8_resolves_relative_paths_and_reads_extinf_metadata(
    tmp_path: Path,
) -> None:
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    playlist = music_dir / "Road Trip.m3u8"
    playlist.write_text(
        "\ufeff#EXTM3U\n"
        "#EXTINF:183,The Example - First Song\n"
        "first song.mp3\n"
        "#EXTVLCOPT:network-caching=1000\n"
        "#EXTINF:-1,Second Song\n"
        "folder/second song.mp3\n",
        encoding="utf-8",
    )

    parsed = read_playlist_file(playlist)

    assert [entry.path for entry in parsed.entries] == [
        (music_dir / "first song.mp3").resolve(),
        (music_dir / "folder" / "second song.mp3").resolve(),
    ]
    assert parsed.entries[0].title == "The Example - First Song"
    assert parsed.entries[0].duration_seconds == 183
    assert parsed.entries[1].duration_seconds == -1
    assert parsed.skipped_entries == ()


def test_read_playlist_file_accepts_file_uris_and_absolute_paths(tmp_path: Path) -> None:
    media_path = (tmp_path / "music" / "café.mp3").resolve()
    playlist = tmp_path / "local.m3u"
    playlist.write_text(
        f"#EXTM3U\n{media_path.as_uri()}\n{media_path}\n",
        encoding="utf-8",
    )

    parsed = read_playlist_file(playlist)

    assert [entry.path for entry in parsed.entries] == [media_path, media_path]
    assert parsed.skipped_entries == ()


def test_read_playlist_file_skips_remote_and_unsupported_uri_entries(tmp_path: Path) -> None:
    local_path = (tmp_path / "local.mp3").resolve()
    playlist = tmp_path / "remote.m3u"
    playlist.write_text(
        "#EXTM3U\nhttps://example.invalid/stream.mp3\n"
        "ftp://example.invalid/song.mp3\n"
        f"{local_path.as_uri()}\n",
        encoding="utf-8",
    )

    parsed = read_playlist_file(playlist)

    assert len(parsed.entries) == 1
    assert parsed.entries[0].path == local_path
    assert parsed.skipped_entries == (
        "https://example.invalid/stream.mp3",
        "ftp://example.invalid/song.mp3",
    )


def test_write_m3u8_uses_relative_paths_and_round_trips_unicode(tmp_path: Path) -> None:
    media_path = tmp_path / "Music" / "Björk" / "Jóga.mp3"
    destination = tmp_path / "Exports" / "Favorites.m3u8"
    tracks = [
        ExportTrack(
            path=str(media_path),
            title="Jóga",
            artist="Björk",
            duration_seconds=226.8,
        ),
        ExportTrack(
            path=str(tmp_path / "Music" / "Second.mp3"),
            title="Second",
            artist="Various Artists",
            duration_seconds=None,
        ),
    ]

    assert write_playlist_file(destination, tracks) == 2
    content = destination.read_text(encoding="utf-8")
    assert content.startswith("#EXTM3U\n")
    assert "#EXTINF:226,Björk - Jóga\n" in content
    assert "#EXTINF:-1,Various Artists - Second\n" in content
    assert ".." in content

    parsed = read_playlist_file(destination)
    assert [entry.path for entry in parsed.entries] == [
        media_path.resolve(),
        (tmp_path / "Music" / "Second.mp3").resolve(),
    ]


@pytest.mark.parametrize("suffix", [".m3u", ".m3u8"])
def test_write_playlist_file_supports_both_extensions(tmp_path: Path, suffix: str) -> None:
    destination = tmp_path / f"Empty{suffix}"
    assert write_playlist_file(destination, []) == 0
    assert destination.read_text(encoding="utf-8") == "#EXTM3U\n"


def test_playlist_files_reject_unsupported_extensions_and_invalid_utf8(
    tmp_path: Path,
) -> None:
    invalid_extension = tmp_path / "playlist.pls"
    with pytest.raises(ValueError, match=".m3u or .m3u8"):
        read_playlist_file(invalid_extension)

    invalid_encoding = tmp_path / "playlist.m3u8"
    invalid_encoding.write_bytes(b"#EXTM3U\n\xff\xfe")
    with pytest.raises(ValueError, match="UTF-8"):
        read_playlist_file(invalid_encoding)
