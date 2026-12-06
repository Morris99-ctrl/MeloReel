from __future__ import annotations

import hashlib
from pathlib import Path

from meloreel.database.connection import Database
from meloreel.database.models import (
    Album,
    Artist,
    Genre,
    LibraryLocation,
    Track,
    TrackGenre,
)
from meloreel.music.library_audit import MusicLibraryAuditService


def _create_audit_library(tmp_path: Path) -> tuple[Database, dict[str, object]]:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    music = tmp_path / "music"
    music.mkdir()
    artwork = tmp_path / "artwork.jpg"
    artwork.write_bytes(b"local-artwork")

    duplicate_bytes = b"identical-audio"
    different_bytes = b"other-audio!!!!"
    assert len(duplicate_bytes) == len(different_bytes)

    first_path = music / "first.mp3"
    second_path = music / "second.mp3"
    different_path = music / "different.mp3"
    incomplete_path = music / "bare.mp3"
    broken_art_path = music / "broken-art.mp3"
    first_path.write_bytes(duplicate_bytes)
    second_path.write_bytes(duplicate_bytes)
    different_path.write_bytes(different_bytes)
    incomplete_path.write_bytes(b"incomplete-audio")
    broken_art_path.write_bytes(b"broken-art-audio")

    missing_artwork = tmp_path / "missing-cover.jpg"
    missing_file = music / "not-present.mp3"
    ids: dict[str, object] = {"paths": {
        "first": first_path,
        "second": second_path,
        "different": different_path,
        "incomplete": incomplete_path,
        "broken_art": broken_art_path,
        "missing": missing_file,
    }}

    with database.session() as session:
        location = LibraryLocation(path=str(music), media_type="music")
        artist = Artist(name="Test Artist", name_key="test artist")
        album = Album(
            title="Test Album",
            identity_key="test artist::test album",
            artist=artist,
            release_year=2022,
            artwork_path=str(artwork),
        )
        genre = Genre(name="Electronic", name_key="electronic")
        session.add_all([location, artist, album, genre])
        session.flush()

        first = Track(
            library_location_id=location.id,
            path=str(first_path),
            file_size=first_path.stat().st_size,
            modified_at_ns=first_path.stat().st_mtime_ns,
            title="First Duplicate",
            artist_id=artist.id,
            album_id=album.id,
            duration_seconds=180.0,
            release_year=2022,
            codec="mp3",
            artwork_path=None,
        )
        second = Track(
            library_location_id=location.id,
            path=str(second_path),
            file_size=second_path.stat().st_size,
            modified_at_ns=second_path.stat().st_mtime_ns,
            title="Second Duplicate",
            artist_id=artist.id,
            album_id=album.id,
            duration_seconds=180.0,
            release_year=2022,
            codec="mp3",
            artwork_path=None,
        )
        different = Track(
            library_location_id=location.id,
            path=str(different_path),
            file_size=different_path.stat().st_size,
            modified_at_ns=different_path.stat().st_mtime_ns,
            title="Different Content",
            artist_id=artist.id,
            album_id=album.id,
            duration_seconds=200.0,
            release_year=2022,
            codec="mp3",
            artwork_path=None,
        )
        incomplete = Track(
            library_location_id=location.id,
            path=str(incomplete_path),
            file_size=incomplete_path.stat().st_size,
            modified_at_ns=incomplete_path.stat().st_mtime_ns,
            title="bare",
            duration_seconds=None,
            codec=None,
        )
        broken_art = Track(
            library_location_id=location.id,
            path=str(broken_art_path),
            file_size=broken_art_path.stat().st_size,
            modified_at_ns=broken_art_path.stat().st_mtime_ns,
            title="Broken Artwork",
            artist_id=artist.id,
            album_id=None,
            duration_seconds=190.0,
            release_year=2022,
            codec="mp3",
            artwork_path=str(missing_artwork),
        )
        unavailable = Track(
            library_location_id=location.id,
            path=str(missing_file),
            file_size=100,
            modified_at_ns=1,
            title="Unavailable Track",
            artist_id=artist.id,
            album_id=album.id,
            duration_seconds=150.0,
            release_year=2022,
            codec="mp3",
            is_available=False,
        )
        session.add_all([first, second, different, incomplete, broken_art, unavailable])
        session.flush()
        session.add_all([
            TrackGenre(track_id=first.id, genre_id=genre.id),
            TrackGenre(track_id=second.id, genre_id=genre.id),
            TrackGenre(track_id=different.id, genre_id=genre.id),
            TrackGenre(track_id=unavailable.id, genre_id=genre.id),
        ])
        ids.update({
            "first_id": first.id,
            "second_id": second.id,
            "different_id": different.id,
            "incomplete_id": incomplete.id,
            "broken_art_id": broken_art.id,
            "unavailable_id": unavailable.id,
        })

    ids["duplicate_hash"] = hashlib.sha256(duplicate_bytes).hexdigest()
    ids["file_contents"] = {
        path: path.read_bytes()
        for path in (first_path, second_path, different_path, incomplete_path, broken_art_path)
    }
    return database, ids


def test_library_audit_detects_exact_duplicates_and_review_findings_without_changes(
    tmp_path: Path,
) -> None:
    database, seeded = _create_audit_library(tmp_path)
    progress = []
    try:
        report = MusicLibraryAuditService(database).run(progress=progress.append)

        assert report.total_tracks == 6
        assert report.available_tracks == 5
        assert report.unavailable_tracks == 1
        assert report.files_checked == 5
        assert report.files_hashed == 5
        assert report.duplicate_file_count == 2
        assert len(report.duplicate_groups) == 1

        group = report.duplicate_groups[0]
        assert group.sha256 == seeded["duplicate_hash"]
        assert group.size_bytes == len(b"identical-audio")
        assert {track.id for track in group.tracks} == {
            seeded["first_id"],
            seeded["second_id"],
        }

        categories = report.issue_counts
        assert categories["duplicate_content"] == 2
        assert categories["unavailable_entry"] == 1
        assert categories["filename_title"] == 1
        assert categories["missing_artist"] == 1
        assert categories["missing_album"] == 2
        assert categories["missing_year"] == 1
        assert categories["missing_genre"] == 2
        assert categories["missing_duration"] == 1
        assert categories["missing_codec"] == 1
        assert categories["missing_artwork"] == 1
        assert categories["broken_artwork_reference"] == 1
        assert categories.get("file_missing", 0) == 0

        assert progress
        assert progress[-1].completed == progress[-1].total
        with database.session() as session:
            unavailable = session.get(Track, seeded["unavailable_id"])
            assert unavailable is not None
            assert unavailable.is_available is False
            assert session.query(Track).count() == 6

        for path, original_bytes in seeded["file_contents"].items():
            assert path.read_bytes() == original_bytes
    finally:
        database.close()


def test_library_audit_reports_missing_indexed_files_and_changed_sizes(
    tmp_path: Path,
) -> None:
    database, seeded = _create_audit_library(tmp_path)
    try:
        with database.session() as session:
            different = session.get(Track, seeded["different_id"])
            assert different is not None
            different.file_size += 1

            unavailable = session.get(Track, seeded["unavailable_id"])
            assert unavailable is not None
            unavailable.is_available = True

        report = MusicLibraryAuditService(database).run()
        assert report.issue_counts["file_size_changed"] == 1
        assert report.issue_counts["file_missing"] == 1
    finally:
        database.close()
