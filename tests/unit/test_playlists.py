from __future__ import annotations

from pathlib import Path

import pytest

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, PlaylistTrack, Track
from meloreel.music.playlists import PlaylistService


def _database_with_tracks(tmp_path: Path) -> tuple[Database, list[int]]:
    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    track_ids: list[int] = []
    with database.session() as session:
        location = LibraryLocation(path=str(tmp_path / "music"), media_type="music")
        session.add(location)
        session.flush()
        for index, title in enumerate(("First Song", "Second Song", "Third Song"), start=1):
            track = Track(
                library_location_id=location.id,
                path=str(tmp_path / "music" / f"{index}.mp3"),
                file_size=1000,
                modified_at_ns=index,
                title=title,
            )
            session.add(track)
            session.flush()
            track_ids.append(track.id)
    return database, track_ids


def test_playlist_create_add_and_list_tracks_in_order(tmp_path: Path) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Road Trip")
        assert service.add_tracks(playlist_id, [track_ids[1], track_ids[0]]) == 2
        tracks = service.list_tracks(playlist_id)

        assert [track.title for track in tracks] == ["Second Song", "First Song"]
        assert service.list_playlists()[0].track_count == 2
    finally:
        database.close()


def test_playlist_rejects_duplicate_names_and_ignores_duplicate_membership(tmp_path: Path) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Favorites")
        with pytest.raises(ValueError, match="already exists"):
            service.create_playlist(" favorites ")

        assert service.add_tracks(playlist_id, [track_ids[0], track_ids[0]]) == 1
        assert service.add_tracks(playlist_id, [track_ids[0]]) == 0
        assert len(service.list_tracks(playlist_id)) == 1
    finally:
        database.close()


def test_playlist_rejects_unknown_track_ids(tmp_path: Path) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Favorites")
        with pytest.raises(ValueError, match="no longer exist"):
            service.add_tracks(playlist_id, [999999])
    finally:
        database.close()


def test_deleting_playlist_cascades_membership_rows(tmp_path: Path) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Temporary")
        service.add_tracks(playlist_id, [track_ids[0]])
        assert service.delete_playlist(playlist_id) is True
        with database.session() as session:
            assert session.query(PlaylistTrack).count() == 0
        assert service.delete_playlist(playlist_id) is False
    finally:
        database.close()


def test_playlist_can_remove_a_track_without_deleting_the_library_track(tmp_path: Path) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Favorites")
        service.add_tracks(playlist_id, [track_ids[0], track_ids[1]])

        assert service.remove_track(playlist_id, track_ids[0]) is True
        assert service.remove_track(playlist_id, track_ids[0]) is False
        assert [track.title for track in service.list_tracks(playlist_id)] == ["Second Song"]
        with database.session() as session:
            assert session.get(Track, track_ids[0]) is not None
    finally:
        database.close()
