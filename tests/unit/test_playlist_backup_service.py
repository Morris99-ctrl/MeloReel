from __future__ import annotations

from pathlib import Path

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Track
from meloreel.music.playlist_backup import PlaylistBackupPlaylist, PlaylistBackupTrack
from meloreel.music.playlists import PlaylistService


def _database_with_tracks(
    database_path: Path,
    music_directory: Path,
    track_count: int,
) -> tuple[Database, list[int]]:
    database = Database.from_path(database_path)
    database.initialize()
    track_ids: list[int] = []
    with database.session() as session:
        location = LibraryLocation(path=str(music_directory), media_type="music")
        session.add(location)
        session.flush()
        for index in range(1, track_count + 1):
            track = Track(
                library_location_id=location.id,
                path=str(music_directory / f"{index}.mp3"),
                file_size=100,
                modified_at_ns=index,
                title=f"Track {index}",
            )
            session.add(track)
            session.flush()
            track_ids.append(track.id)
    return database, track_ids


def test_backup_snapshot_preserves_descriptions_order_and_unavailable_tracks(
    tmp_path: Path,
) -> None:
    music_directory = tmp_path / "music"
    source, track_ids = _database_with_tracks(
        tmp_path / "source.db",
        music_directory,
        3,
    )
    service = PlaylistService(source)
    try:
        playlist_id = service.create_playlist("Night Drive", "Late night favourites")
        service.add_tracks(playlist_id, [track_ids[1], track_ids[2], track_ids[0]])
        with source.session() as session:
            unavailable = session.get(Track, track_ids[1])
            assert unavailable is not None
            unavailable.is_available = False

        snapshot = service.create_backup_snapshot()

        assert len(snapshot) == 1
        assert snapshot[0].name == "Night Drive"
        assert snapshot[0].description == "Late night favourites"
        assert [track.path for track in snapshot[0].tracks] == [
            str(music_directory / "2.mp3"),
            str(music_directory / "3.mp3"),
            str(music_directory / "1.mp3"),
        ]
        assert [track.is_available for track in snapshot[0].tracks] == [
            False,
            True,
            True,
        ]
    finally:
        source.close()


def test_restore_backup_renames_collisions_and_reports_missing_paths(
    tmp_path: Path,
) -> None:
    music_directory = tmp_path / "music"
    source, source_ids = _database_with_tracks(
        tmp_path / "source.db",
        music_directory,
        3,
    )
    source_service = PlaylistService(source)
    destination, destination_ids = _database_with_tracks(
        tmp_path / "destination.db",
        music_directory,
        2,
    )
    destination_service = PlaylistService(destination)
    try:
        source_playlist_id = source_service.create_playlist(
            "Road Trip",
            "Keep the original description",
        )
        source_service.add_tracks(
            source_playlist_id,
            [source_ids[1], source_ids[2], source_ids[0]],
        )
        with source.session() as session:
            unavailable = session.get(Track, source_ids[1])
            assert unavailable is not None
            unavailable.is_available = False

        backup = source_service.create_backup_snapshot()
        destination_service.create_playlist("Road Trip", "Existing playlist must survive")
        with destination.session() as session:
            unavailable = session.get(Track, destination_ids[1])
            assert unavailable is not None
            unavailable.is_available = False

        summary = destination_service.restore_backup(backup)

        assert summary.playlist_count == 1
        assert summary.restored_track_count == 2
        assert summary.missing_paths == (str(music_directory / "3.mp3"),)
        assert summary.duplicate_count == 0
        assert summary.unavailable_count == 1
        assert summary.renamed_playlist_count == 1
        assert len(summary.playlist_ids) == 1
        restored_tracks = destination_service.list_export_tracks(summary.playlist_ids[0])
        assert [track.path for track in restored_tracks] == [
            str(music_directory / "2.mp3"),
            str(music_directory / "1.mp3"),
        ]
        assert [track.is_available for track in restored_tracks] == [False, True]
        playlists = destination_service.list_playlists()
        assert [(item.name, item.track_count) for item in playlists] == [
            ("Road Trip", 0),
            ("Road Trip (Restored)", 2),
        ]
        with destination.session() as session:
            original = session.query(__import__(
                "meloreel.database.models", fromlist=["Playlist"]
            ).Playlist).filter_by(name="Road Trip").one()
            assert original.description == "Existing playlist must survive"
    finally:
        source.close()
        destination.close()


def test_restore_backup_skips_duplicate_paths_and_keeps_empty_playlists(
    tmp_path: Path,
) -> None:
    music_directory = tmp_path / "music"
    database, _track_ids = _database_with_tracks(
        tmp_path / "library.db",
        music_directory,
        1,
    )
    service = PlaylistService(database)
    try:
        track = PlaylistBackupTrack(
            path=str(music_directory / "1.mp3"),
            title="Track 1",
            artist="Unknown Artist",
            album="Unknown Album",
            duration_seconds=None,
            is_available=True,
        )
        backup = (
            PlaylistBackupPlaylist(
                name="Duplicates",
                description=None,
                tracks=(track, track),
            ),
            PlaylistBackupPlaylist(
                name="Empty Mix",
                description="No tracks yet",
                tracks=(),
            ),
        )

        summary = service.restore_backup(backup)

        assert summary.playlist_count == 2
        assert summary.restored_track_count == 1
        assert summary.duplicate_count == 1
        assert summary.missing_paths == ()
        assert [item.name for item in service.list_playlists()] == [
            "Duplicates",
            "Empty Mix",
        ]
        assert service.list_playlists()[0].track_count == 1
        assert service.list_playlists()[1].track_count == 0
    finally:
        database.close()
