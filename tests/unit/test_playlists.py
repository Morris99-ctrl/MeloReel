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


def test_playlist_rename_normalizes_name_and_preserves_tracks_and_order(
    tmp_path: Path,
) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Road Trip")
        service.add_tracks(playlist_id, [track_ids[1], track_ids[0]])

        assert service.rename_playlist(playlist_id, "  Night   Drive Mix  ") is True

        playlists = service.list_playlists()
        assert [(playlist.id, playlist.name, playlist.track_count) for playlist in playlists] == [
            (playlist_id, "Night Drive Mix", 2)
        ]
        assert [track.id for track in service.list_tracks(playlist_id)] == [
            track_ids[1], track_ids[0]
        ]
    finally:
        database.close()


def test_playlist_rename_rejects_duplicate_names_case_insensitively(
    tmp_path: Path,
) -> None:
    database, _track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        first_id = service.create_playlist("Favorites")
        second_id = service.create_playlist("Road Trip")

        with pytest.raises(ValueError, match="already exists"):
            service.rename_playlist(first_id, " road TRIP ")

        assert [(playlist.id, playlist.name) for playlist in service.list_playlists()] == [
            (first_id, "Favorites"),
            (second_id, "Road Trip"),
        ]
        assert service.rename_playlist(first_id, " favorites ") is True
        assert service.list_playlists()[0].name == "favorites"
    finally:
        database.close()


@pytest.mark.parametrize(
    "invalid_name",
    ["", "   ", "\u2003", "x" * 161],
)
def test_playlist_rename_rejects_blank_and_overlong_names(
    tmp_path: Path,
    invalid_name: str,
) -> None:
    database, _track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Original")
        with pytest.raises(ValueError):
            service.rename_playlist(playlist_id, invalid_name)
        assert service.list_playlists()[0].name == "Original"
        assert service.rename_playlist(999999, "Valid Name") is False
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


def test_playlist_track_order_can_be_moved_in_both_directions(tmp_path: Path) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Queue")
        service.add_tracks(playlist_id, track_ids)

        assert service.move_track(playlist_id, track_ids[1], -1) is True
        assert [track.id for track in service.list_tracks(playlist_id)] == [
            track_ids[1], track_ids[0], track_ids[2]
        ]
        assert service.move_track(playlist_id, track_ids[1], 1) is True
        assert [track.id for track in service.list_tracks(playlist_id)] == track_ids
        assert service.move_track(playlist_id, track_ids[0], -1) is False
        assert service.move_track(playlist_id, track_ids[2], 1) is False
    finally:
        database.close()


def test_playlist_reordering_preserves_unavailable_memberships(tmp_path: Path) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Queue")
        service.add_tracks(playlist_id, track_ids)
        with database.session() as session:
            hidden_track = session.get(Track, track_ids[1])
            assert hidden_track is not None
            hidden_track.is_available = False

        assert [track.id for track in service.list_tracks(playlist_id)] == [
            track_ids[0], track_ids[2]
        ]
        assert service.move_track(playlist_id, track_ids[2], -1) is True
        assert [track.id for track in service.list_tracks(playlist_id)] == [
            track_ids[2], track_ids[0]
        ]
        with database.session() as session:
            assert session.query(PlaylistTrack).filter_by(track_id=track_ids[1]).count() == 1
    finally:
        database.close()


def test_playlist_move_rejects_invalid_offsets_and_unknown_entries(tmp_path: Path) -> None:
    database, track_ids = _database_with_tracks(tmp_path)
    service = PlaylistService(database)
    try:
        playlist_id = service.create_playlist("Queue")
        service.add_tracks(playlist_id, [track_ids[0]])
        with pytest.raises(ValueError, match="offset must be -1 or 1"):
            service.move_track(playlist_id, track_ids[0], 2)
        assert service.move_track(playlist_id, 999999, -1) is False
        assert service.move_track(999999, track_ids[0], 1) is False
    finally:
        database.close()
