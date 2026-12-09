from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select

from meloreel.database.connection import Database
from meloreel.database.models import Album, Artist, Genre, LibraryLocation, Track, TrackGenre
from meloreel.music.library import MusicLibraryService
from meloreel.music.metadata import AudioMetadata


class FakeMetadataExtractor:
    supported_extensions = frozenset({".mp3", ".flac"})

    def __init__(self) -> None:
        self.calls: list[Path] = []
        self.metadata = AudioMetadata(
            title="Night Drive",
            artist="Example Artist",
            album_artist="Example Artist",
            album="After Hours",
            genre="hip hop; RnB",
            year="2024-05-01",
            duration_seconds=214.5,
            track_number=3,
            disc_number=1,
            bitrate_kbps=320,
            sample_rate_hz=44100,
            channels=2,
            codec="mp3",
            mime_type="audio/mpeg",
        )

    def extract(self, path: Path) -> AudioMetadata:
        self.calls.append(path)
        return self.metadata


def _make_service(tmp_path: Path, extractor: FakeMetadataExtractor):
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    service = MusicLibraryService(
        database,
        tmp_path / "artwork",
        metadata_extractor=extractor,
    )
    return database, service


def test_scan_indexes_audio_metadata_and_genres_without_changing_source(tmp_path: Path) -> None:
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    audio_file = music_dir / "01-night-drive.mp3"
    original_bytes = b"not-a-real-mp3-file-used-by-fake-extractor"
    audio_file.write_bytes(original_bytes)

    extractor = FakeMetadataExtractor()
    database, service = _make_service(tmp_path, extractor)
    try:
        location_id = service.add_location(music_dir)
        result = service.scan_location(location_id)

        assert result.files_found == 1
        assert result.files_added == 1
        assert result.files_failed == 0
        assert audio_file.read_bytes() == original_bytes

        tracks = service.list_tracks(location_id=location_id)
        assert len(tracks) == 1
        assert tracks[0].title == "Night Drive"
        assert tracks[0].artist == "Example Artist"
        assert tracks[0].album == "After Hours"
        assert tracks[0].album_artist == "Example Artist"
        assert tracks[0].release_year == 2024
        assert tracks[0].disc_number == 1
        assert tracks[0].track_number == 3
        assert tracks[0].genres == "Hip-Hop, R&B"

        with database.session() as session:
            assert session.scalar(select(func.count(Artist.id))) == 1
            assert session.scalar(select(func.count(Album.id))) == 1
            assert session.scalar(select(func.count(Genre.id))) == 2
            track = session.scalar(select(Track))
            assert track is not None
            assert track.track_number == 3
            assert track.release_year == 2024
            assert track.duration_seconds == 214.5
            assert session.scalar(select(func.count(TrackGenre.track_id))) == 2
    finally:
        database.close()


def test_second_scan_skips_unchanged_files(tmp_path: Path) -> None:
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    (music_dir / "song.mp3").write_bytes(b"fake audio")

    extractor = FakeMetadataExtractor()
    database, service = _make_service(tmp_path, extractor)
    try:
        location_id = service.add_location(music_dir)
        first = service.scan_location(location_id)
        second = service.scan_location(location_id)

        assert first.files_added == 1
        assert second.files_unchanged == 1
        assert len(extractor.calls) == 1
    finally:
        database.close()


def test_scanner_reports_a_bad_file_and_continues(tmp_path: Path) -> None:
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    (music_dir / "good.mp3").write_bytes(b"good")
    (music_dir / "bad.mp3").write_bytes(b"bad")

    class PartiallyFailingExtractor(FakeMetadataExtractor):
        def extract(self, path: Path) -> AudioMetadata:
            self.calls.append(path)
            if path.name == "bad.mp3":
                raise ValueError("corrupt metadata")
            return self.metadata

    extractor = PartiallyFailingExtractor()
    database, service = _make_service(tmp_path, extractor)
    try:
        location_id = service.add_location(music_dir)
        result = service.scan_location(location_id)

        assert result.files_added == 1
        assert result.files_failed == 1
        assert len(service.list_tracks(location_id=location_id)) == 1
        assert any("corrupt metadata" in error for error in result.errors)
    finally:
        database.close()


def test_overlapping_music_roots_are_rejected(tmp_path: Path) -> None:
    parent = tmp_path / "Music"
    child = parent / "Albums"
    child.mkdir(parents=True)

    database, service = _make_service(tmp_path, FakeMetadataExtractor())
    try:
        service.add_location(parent)
        with pytest.raises(ValueError, match="overlaps"):
            service.add_location(child)
    finally:
        database.close()


def test_embedded_artwork_is_cached_outside_the_audio_file(tmp_path: Path) -> None:
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    audio_file = music_dir / "cover-song.mp3"
    original_bytes = b"original audio bytes"
    audio_file.write_bytes(original_bytes)

    extractor = FakeMetadataExtractor()
    extractor.metadata = AudioMetadata(
        title="Cover Song",
        artist="Example Artist",
        album="Artwork Album",
        artwork_bytes=b"\x89PNG\r\n\x1a\n" + b"test-png-payload",
        artwork_mime_type="image/png",
    )
    database, service = _make_service(tmp_path, extractor)
    try:
        location_id = service.add_location(music_dir)
        result = service.scan_location(location_id)
        tracks = service.list_tracks(location_id=location_id)

        assert result.files_added == 1
        assert len(tracks) == 1
        assert tracks[0].artwork_path is not None
        assert Path(tracks[0].artwork_path).is_file()
        assert Path(tracks[0].artwork_path).parent == (tmp_path / "artwork").resolve()
        assert audio_file.read_bytes() == original_bytes
    finally:
        database.close()


def test_deleted_source_files_are_marked_unavailable_not_deleted(tmp_path: Path) -> None:
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    audio_file = music_dir / "song.mp3"
    audio_file.write_bytes(b"fake audio")

    database, service = _make_service(tmp_path, FakeMetadataExtractor())
    try:
        location_id = service.add_location(music_dir)
        service.scan_location(location_id)
        audio_file.unlink()
        second = service.scan_location(location_id)

        assert second.files_found == 0
        assert service.list_tracks(location_id=location_id) == []
        with database.session() as session:
            track = session.scalar(select(Track))
            assert track is not None
            assert track.is_available is False
    finally:
        database.close()


def test_metadata_pipeline_upgrade_rescans_unchanged_source_file(tmp_path: Path) -> None:
    music_dir = tmp_path / "music"
    music_dir.mkdir()
    (music_dir / "song.mp3").write_bytes(b"stable audio bytes")

    extractor = FakeMetadataExtractor()
    database, service = _make_service(tmp_path, extractor)
    try:
        location_id = service.add_location(music_dir)
        first = service.scan_location(location_id)
        assert first.files_added == 1
        assert len(extractor.calls) == 1

        with database.session() as session:
            track = session.scalar(select(Track))
            assert track is not None
            track.metadata_version = 2  # Simulate the previous metadata pipeline.

        second = service.scan_location(location_id)

        assert second.files_updated == 1
        assert second.files_unchanged == 0
        assert len(extractor.calls) == 2
        with database.session() as session:
            track = session.scalar(select(Track))
            assert track is not None
            assert track.metadata_version == 3
    finally:
        database.close()

def test_relocate_music_library_preserves_track_identity_and_reuses_metadata(
    tmp_path: Path,
) -> None:
    old_root = tmp_path / "MusicBefore"
    old_file = old_root / "Albums" / "After Hours" / "01-night-drive.mp3"
    old_file.parent.mkdir(parents=True)
    old_file.write_bytes(b"same audio bytes")
    new_root = tmp_path / "MusicAfter"
    new_file = new_root / "Albums" / "After Hours" / old_file.name

    extractor = FakeMetadataExtractor()
    database, service = _make_service(tmp_path, extractor)
    try:
        location_id = service.add_location(old_root)
        service.scan_location(location_id)
        with database.session() as session:
            original = session.scalar(select(Track))
            assert original is not None
            original_id = original.id

        old_root.rename(new_root)
        result = service.relocate_location(location_id, new_root)

        assert result.location_id == location_id
        assert result.previous_path == str(old_root.resolve())
        assert result.current_path == str(new_root.resolve())
        assert result.records_updated == 1
        assert result.files_found == 1
        assert result.files_missing == 0
        assert result.files_size_changed == 0

        with database.session() as session:
            relocated = session.get(Track, original_id)
            location = session.get(LibraryLocation, location_id)
            assert relocated is not None
            assert location is not None
            assert relocated.path == str(new_file.resolve())
            assert relocated.library_location_id == location_id
            assert relocated.is_available is True
            assert location.path == str(new_root.resolve())
            assert location.last_scanned_at is None

        scan = service.scan_location(location_id)
        assert scan.files_unchanged == 1
        assert len(extractor.calls) == 1
        assert not old_file.exists()
        assert new_file.is_file()
    finally:
        database.close()


def test_relocate_music_library_marks_unmatched_tracks_unavailable(
    tmp_path: Path,
) -> None:
    old_root = tmp_path / "MusicBefore"
    old_root.mkdir()
    missing_file = old_root / "missing-track.mp3"
    missing_file.write_bytes(b"audio")
    kept_file = old_root / "kept-track.flac"
    kept_file.write_bytes(b"other audio")
    new_root = tmp_path / "MusicAfter"

    database, service = _make_service(tmp_path, FakeMetadataExtractor())
    try:
        location_id = service.add_location(old_root)
        service.scan_location(location_id)
        old_root.rename(new_root)
        (new_root / missing_file.name).unlink()

        result = service.relocate_location(location_id, new_root)

        assert result.records_updated == 2
        assert result.files_found == 1
        assert result.files_missing == 1
        with database.session() as session:
            records = {
                Path(track.path).name: track
                for track in session.scalars(select(Track)).all()
            }
            assert records[kept_file.name].is_available is True
            assert records[missing_file.name].is_available is False
            assert records[missing_file.name].path == str(
                (new_root / missing_file.name).resolve()
            )
    finally:
        database.close()


def test_relocate_music_library_rejects_destination_with_no_matching_media(
    tmp_path: Path,
) -> None:
    old_root = tmp_path / "MusicBefore"
    old_root.mkdir()
    media_file = old_root / "track.mp3"
    media_file.write_bytes(b"audio")
    destination = tmp_path / "WrongFolder"
    destination.mkdir()

    database, service = _make_service(tmp_path, FakeMetadataExtractor())
    try:
        location_id = service.add_location(old_root)
        service.scan_location(location_id)

        with pytest.raises(ValueError, match="No indexed media files"):
            service.relocate_location(location_id, destination)

        with database.session() as session:
            from meloreel.database.models import LibraryLocation

            location = session.get(LibraryLocation, location_id)
            track = session.scalar(select(Track))
            assert location is not None
            assert track is not None
            assert location.path == str(old_root.resolve())
            assert track.path == str(media_file.resolve())
            assert track.is_available is True
    finally:
        database.close()


def test_relocate_music_library_rejects_overlapping_destination(
    tmp_path: Path,
) -> None:
    old_root = tmp_path / "MusicBefore"
    old_root.mkdir()
    other_root = tmp_path / "OtherMusic"
    destination = other_root / "Nested"
    destination.mkdir(parents=True)

    database, service = _make_service(tmp_path, FakeMetadataExtractor())
    try:
        location_id = service.add_location(old_root)
        service.add_location(other_root)
        with pytest.raises(ValueError, match="overlaps another registered"):
            service.relocate_location(location_id, destination)
    finally:
        database.close()

def test_relocate_music_library_defers_changed_file_metadata_to_scan(
    tmp_path: Path,
) -> None:
    old_root = tmp_path / "MusicBefore"
    old_root.mkdir()
    old_file = old_root / "track.mp3"
    old_file.write_bytes(b"small")
    new_root = tmp_path / "MusicAfter"

    extractor = FakeMetadataExtractor()
    database, service = _make_service(tmp_path, extractor)
    try:
        location_id = service.add_location(old_root)
        service.scan_location(location_id)
        with database.session() as session:
            original = session.scalar(select(Track))
            assert original is not None
            original_id = original.id
            original_size = original.file_size

        old_root.rename(new_root)
        new_file = new_root / old_file.name
        new_file.write_bytes(b"larger replacement media")

        result = service.relocate_location(location_id, new_root)

        assert result.files_found == 1
        assert result.files_size_changed == 1
        with database.session() as session:
            relocated = session.get(Track, original_id)
            assert relocated is not None
            assert relocated.file_size == original_size

        scan = service.scan_location(location_id)
        assert scan.files_updated == 1
        with database.session() as session:
            refreshed = session.get(Track, original_id)
            assert refreshed is not None
            assert refreshed.file_size == new_file.stat().st_size
            assert refreshed.is_available is True
        assert len(extractor.calls) == 2
    finally:
        database.close()
