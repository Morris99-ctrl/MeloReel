"""Local playlist use cases backed by SQLite."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from meloreel.database.connection import Database
from meloreel.database.models import Playlist, PlaylistTrack, Track, TrackGenre
from meloreel.music.library import TrackListItem
from meloreel.music.playlist_backup import PlaylistBackupPlaylist, PlaylistBackupTrack


@dataclass(frozen=True, slots=True)
class PlaylistSummary:
    id: int
    name: str
    track_count: int
    description: str | None = None


@dataclass(frozen=True, slots=True)
class PlaylistImportSummary:
    playlist_id: int
    playlist_name: str
    added_count: int
    duplicate_count: int
    missing_paths: tuple[str, ...]
    unavailable_paths: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlaylistExportTrack:
    path: str
    title: str
    artist: str
    duration_seconds: float | None
    is_available: bool


@dataclass(frozen=True, slots=True)
class PlaylistRestoreSummary:
    playlist_count: int
    restored_track_count: int
    missing_paths: tuple[str, ...]
    duplicate_count: int
    unavailable_count: int
    renamed_playlist_count: int
    playlist_ids: tuple[int, ...]


def _path_key(value: str | Path) -> str:
    resolved = Path(value).expanduser().resolve(strict=False)
    return os.path.normcase(os.path.normpath(str(resolved)))


def _clean_description(description: str | None) -> str | None:
    if description is None:
        return None
    cleaned = description.replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(cleaned) > 2000:
        raise ValueError("Playlist descriptions cannot exceed 2,000 characters.")
    return cleaned or None


class PlaylistService:
    """Create, populate, browse and delete persistent local playlists."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def create_playlist(self, name: str, description: str | None = None) -> int:
        cleaned = " ".join(name.split()).strip()
        if not cleaned:
            raise ValueError("Playlist name cannot be empty.")
        if len(cleaned) > 160:
            raise ValueError("Playlist names cannot exceed 160 characters.")
        key = cleaned.casefold()
        cleaned_description = _clean_description(description)
        with self.database.session() as session:
            existing = session.scalar(select(Playlist).where(Playlist.name_key == key))
            if existing is not None:
                raise ValueError(f'A playlist named "{cleaned}" already exists.')
            playlist = Playlist(name=cleaned, name_key=key, description=cleaned_description)
            session.add(playlist)
            session.flush()
            return playlist.id

    def rename_playlist(self, playlist_id: int, name: str) -> bool:
        """Rename a playlist while preserving its identity and track ordering."""

        cleaned = " ".join(name.split()).strip()
        if not cleaned:
            raise ValueError("Playlist name cannot be empty.")
        if len(cleaned) > 160:
            raise ValueError("Playlist names cannot exceed 160 characters.")
        key = cleaned.casefold()
        with self.database.session() as session:
            playlist = session.get(Playlist, playlist_id)
            if playlist is None:
                return False
            existing_id = session.scalar(
                select(Playlist.id).where(
                    Playlist.name_key == key,
                    Playlist.id != playlist_id,
                )
            )
            if existing_id is not None:
                raise ValueError(f'A playlist named "{cleaned}" already exists.')
            playlist.name = cleaned
            playlist.name_key = key
            return True

    def update_playlist_description(
        self, playlist_id: int, description: str | None
    ) -> bool:
        """Update or clear a playlist description without changing its identity."""

        cleaned_description = _clean_description(description)
        with self.database.session() as session:
            playlist = session.get(Playlist, playlist_id)
            if playlist is None:
                return False
            playlist.description = cleaned_description
            return True

    def create_playlist_from_paths(
        self, name: str, paths: list[Path]
    ) -> PlaylistImportSummary:
        """Create a playlist from paths already present in the local library.

        The operation is a single transaction. It never scans, copies, moves or
        imports media files. Unknown and unavailable paths are reported, and
        repeated paths are skipped to preserve the database membership rule.
        """

        cleaned = " ".join(name.split()).strip()
        if not cleaned:
            raise ValueError("Playlist name cannot be empty.")
        if len(cleaned) > 160:
            raise ValueError("Playlist names cannot exceed 160 characters.")
        if not paths:
            raise ValueError("The imported playlist does not contain any local track paths.")

        normalized_paths = [Path(path).expanduser().resolve(strict=False) for path in paths]
        key = cleaned.casefold()
        with self.database.session() as session:
            existing = session.scalar(select(Playlist).where(Playlist.name_key == key))
            if existing is not None:
                raise ValueError(f'A playlist named "{cleaned}" already exists.')

            track_rows = session.execute(
                select(Track.id, Track.path, Track.is_available)
            ).all()
            tracks_by_path = {
                _path_key(row.path): (int(row.id), bool(row.is_available))
                for row in track_rows
            }

            playlist = Playlist(name=cleaned, name_key=key)
            session.add(playlist)
            session.flush()

            seen_paths: set[str] = set()
            added_count = 0
            duplicate_count = 0
            missing_paths: list[str] = []
            unavailable_paths: list[str] = []
            for path in normalized_paths:
                path_key = _path_key(path)
                if path_key in seen_paths:
                    duplicate_count += 1
                    continue
                seen_paths.add(path_key)

                match = tracks_by_path.get(path_key)
                if match is None:
                    missing_paths.append(str(path))
                    continue
                track_id, is_available = match
                if not is_available:
                    unavailable_paths.append(str(path))
                    continue

                session.add(
                    PlaylistTrack(
                        playlist_id=playlist.id,
                        track_id=track_id,
                        position=added_count,
                    )
                )
                added_count += 1

            return PlaylistImportSummary(
                playlist_id=playlist.id,
                playlist_name=cleaned,
                added_count=added_count,
                duplicate_count=duplicate_count,
                missing_paths=tuple(missing_paths),
                unavailable_paths=tuple(unavailable_paths),
            )

    def list_export_tracks(self, playlist_id: int) -> list[PlaylistExportTrack]:
        """Return all playlist memberships in stored order, including unavailable files."""

        with self.database.session() as session:
            entries = session.scalars(
                select(PlaylistTrack)
                .options(
                    joinedload(PlaylistTrack.track).joinedload(Track.artist),
                )
                .where(PlaylistTrack.playlist_id == playlist_id)
                .join(PlaylistTrack.track)
                .order_by(PlaylistTrack.position, PlaylistTrack.id)
            ).all()
            return [
                PlaylistExportTrack(
                    path=entry.track.path,
                    title=entry.track.title,
                    artist=entry.track.artist.name if entry.track.artist else "Unknown Artist",
                    duration_seconds=entry.track.duration_seconds,
                    is_available=entry.track.is_available,
                )
                for entry in entries
            ]

    def create_backup_snapshot(self) -> tuple[PlaylistBackupPlaylist, ...]:
        """Capture every playlist and its ordered paths without filtering unavailable tracks."""

        with self.database.session() as session:
            playlists = session.scalars(
                select(Playlist)
                .options(
                    selectinload(Playlist.entries)
                    .joinedload(PlaylistTrack.track)
                    .joinedload(Track.artist),
                    selectinload(Playlist.entries)
                    .joinedload(PlaylistTrack.track)
                    .joinedload(Track.album),
                )
                .order_by(Playlist.name.collate("NOCASE"))
            ).all()
            snapshot: list[PlaylistBackupPlaylist] = []
            for playlist in playlists:
                entries = sorted(
                    playlist.entries,
                    key=lambda entry: (entry.position, entry.id),
                )
                snapshot.append(
                    PlaylistBackupPlaylist(
                        name=playlist.name,
                        description=playlist.description,
                        tracks=tuple(
                            PlaylistBackupTrack(
                                path=entry.track.path,
                                title=entry.track.title,
                                artist=(
                                    entry.track.artist.name
                                    if entry.track.artist is not None
                                    else "Unknown Artist"
                                ),
                                album=(
                                    entry.track.album.title
                                    if entry.track.album is not None
                                    else "Unknown Album"
                                ),
                                duration_seconds=entry.track.duration_seconds,
                                is_available=entry.track.is_available,
                            )
                            for entry in entries
                        ),
                    )
                )
            return tuple(snapshot)

    def restore_backup(
        self,
        playlists: list[PlaylistBackupPlaylist] | tuple[PlaylistBackupPlaylist, ...],
    ) -> PlaylistRestoreSummary:
        """Restore playlists transactionally, matching only tracks already in the library.

        Existing playlists are never overwritten. Name conflicts receive a
        deterministic " (Restored)" suffix. Known unavailable tracks remain
        linked; paths absent from the current library are reported.
        """

        backup_playlists = tuple(playlists)
        if not backup_playlists:
            return PlaylistRestoreSummary(0, 0, (), 0, 0, 0, ())

        with self.database.session() as session:
            used_name_keys = set(session.scalars(select(Playlist.name_key)).all())
            tracks_by_path = {
                _path_key(row.path): (int(row.id), bool(row.is_available))
                for row in session.execute(
                    select(Track.id, Track.path, Track.is_available)
                ).all()
            }

            playlist_ids: list[int] = []
            missing_paths: list[str] = []
            restored_track_count = 0
            duplicate_count = 0
            unavailable_count = 0
            renamed_playlist_count = 0

            def unique_name(requested_name: str) -> tuple[str, bool]:
                cleaned = " ".join(requested_name.split()).strip()
                if not cleaned:
                    raise ValueError("Restored playlist names cannot be empty.")
                if len(cleaned) > 160:
                    raise ValueError("Restored playlist names cannot exceed 160 characters.")
                if cleaned.casefold() not in used_name_keys:
                    return cleaned, False

                for index in range(1, 10000):
                    suffix = " (Restored)" if index == 1 else f" (Restored {index})"
                    candidate = f"{cleaned[: 160 - len(suffix)].rstrip()}{suffix}"
                    if candidate.casefold() not in used_name_keys:
                        return candidate, True
                raise ValueError(f'Could not find a unique name for playlist "{cleaned}".')

            for backup_playlist in backup_playlists:
                restored_name, renamed = unique_name(backup_playlist.name)
                name_key = restored_name.casefold()
                used_name_keys.add(name_key)
                if renamed:
                    renamed_playlist_count += 1

                playlist = Playlist(
                    name=restored_name,
                    name_key=name_key,
                    description=backup_playlist.description,
                )
                session.add(playlist)
                session.flush()

                seen_paths: set[str] = set()
                position = 0
                for backup_track in backup_playlist.tracks:
                    path_key = _path_key(backup_track.path)
                    if path_key in seen_paths:
                        duplicate_count += 1
                        continue
                    seen_paths.add(path_key)

                    match = tracks_by_path.get(path_key)
                    if match is None:
                        missing_paths.append(backup_track.path)
                        continue

                    track_id, is_available = match
                    session.add(
                        PlaylistTrack(
                            playlist_id=playlist.id,
                            track_id=track_id,
                            position=position,
                        )
                    )
                    position += 1
                    restored_track_count += 1
                    if not is_available:
                        unavailable_count += 1

                playlist_ids.append(int(playlist.id))

            return PlaylistRestoreSummary(
                playlist_count=len(playlist_ids),
                restored_track_count=restored_track_count,
                missing_paths=tuple(missing_paths),
                duplicate_count=duplicate_count,
                unavailable_count=unavailable_count,
                renamed_playlist_count=renamed_playlist_count,
                playlist_ids=tuple(playlist_ids),
            )

    def list_playlists(self) -> list[PlaylistSummary]:
        with self.database.session() as session:
            rows = session.execute(
                select(
                    Playlist.id,
                    Playlist.name,
                    func.count(PlaylistTrack.id),
                    Playlist.description,
                )
                .outerjoin(PlaylistTrack, PlaylistTrack.playlist_id == Playlist.id)
                .group_by(Playlist.id, Playlist.name, Playlist.description)
                .order_by(Playlist.name.collate("NOCASE"))
            ).all()
            return [
                PlaylistSummary(int(row[0]), str(row[1]), int(row[2]), row[3])
                for row in rows
            ]

    def add_tracks(self, playlist_id: int, track_ids: list[int]) -> int:
        unique_ids = list(dict.fromkeys(int(track_id) for track_id in track_ids))
        if not unique_ids:
            return 0
        with self.database.session() as session:
            playlist = session.get(Playlist, playlist_id)
            if playlist is None:
                raise ValueError("The selected playlist no longer exists.")
            existing_ids = set(
                session.scalars(
                    select(PlaylistTrack.track_id).where(
                        PlaylistTrack.playlist_id == playlist_id,
                        PlaylistTrack.track_id.in_(unique_ids),
                    )
                ).all()
            )
            valid_tracks = set(
                session.scalars(select(Track.id).where(Track.id.in_(unique_ids))).all()
            )
            invalid = set(unique_ids) - valid_tracks
            if invalid:
                raise ValueError("One or more selected tracks no longer exist in the library.")
            max_position = session.scalar(
                select(func.max(PlaylistTrack.position)).where(
                    PlaylistTrack.playlist_id == playlist_id
                )
            )
            position = (max_position if max_position is not None else -1) + 1
            added = 0
            for track_id in unique_ids:
                if track_id in existing_ids:
                    continue
                session.add(
                    PlaylistTrack(playlist_id=playlist_id, track_id=track_id, position=position)
                )
                position += 1
                added += 1
            return added

    def list_tracks(self, playlist_id: int) -> list[TrackListItem]:
        with self.database.session() as session:
            entries = session.scalars(
                select(PlaylistTrack)
                .options(
                    joinedload(PlaylistTrack.track).joinedload(Track.artist),
                    joinedload(PlaylistTrack.track).joinedload(Track.album),
                    joinedload(PlaylistTrack.track).selectinload(Track.track_genres).joinedload(TrackGenre.genre),
                )
                .where(PlaylistTrack.playlist_id == playlist_id, Track.is_available.is_(True))
                .join(PlaylistTrack.track)
                .order_by(PlaylistTrack.position)
            ).all()
            result: list[TrackListItem] = []
            for entry in entries:
                track = entry.track
                result.append(
                    TrackListItem(
                        id=track.id,
                        title=track.title,
                        artist=track.artist.name if track.artist else "Unknown Artist",
                        album=track.album.title if track.album else "Unknown Album",
                        genres=", ".join(sorted(link.genre.name for link in track.track_genres)),
                        duration_seconds=track.duration_seconds,
                        path=track.path,
                        artwork_path=track.artwork_path or (track.album.artwork_path if track.album else None),
                        mime_type=track.mime_type,
                        codec=track.codec,
                        disc_number=track.disc_number,
                        track_number=track.track_number,
                    )
                )
            return result

    def remove_track(self, playlist_id: int, track_id: int) -> bool:
        with self.database.session() as session:
            entry = session.scalar(
                select(PlaylistTrack).where(
                    PlaylistTrack.playlist_id == playlist_id,
                    PlaylistTrack.track_id == track_id,
                )
            )
            if entry is None:
                return False
            session.delete(entry)
            return True

    def move_track(self, playlist_id: int, track_id: int, offset: int) -> bool:
        """Move an available playlist track one position up or down.

        Unavailable entries keep their stored positions. The visible tracks swap
        their existing position slots, so hidden files are never discarded or
        silently reordered as a side effect.
        """

        if offset not in (-1, 1):
            raise ValueError("Playlist movement offset must be -1 or 1.")
        with self.database.session() as session:
            if session.get(Playlist, playlist_id) is None:
                return False
            entries = session.scalars(
                select(PlaylistTrack)
                .join(PlaylistTrack.track)
                .where(
                    PlaylistTrack.playlist_id == playlist_id,
                    Track.is_available.is_(True),
                )
                .order_by(PlaylistTrack.position, PlaylistTrack.id)
            ).all()
            current_index = next(
                (index for index, entry in enumerate(entries) if entry.track_id == track_id),
                None,
            )
            if current_index is None:
                return False
            target_index = current_index + offset
            if not 0 <= target_index < len(entries):
                return False
            current_entry = entries[current_index]
            target_entry = entries[target_index]
            current_position = current_entry.position
            current_entry.position = target_entry.position
            target_entry.position = current_position
            return True

    def delete_playlist(self, playlist_id: int) -> bool:
        with self.database.session() as session:
            playlist = session.get(Playlist, playlist_id)
            if playlist is None:
                return False
            session.delete(playlist)
            return True
