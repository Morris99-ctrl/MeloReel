"""Local playlist use cases backed by SQLite."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload, selectinload

from meloreel.database.connection import Database
from meloreel.database.models import Playlist, PlaylistTrack, Track, TrackGenre
from meloreel.music.library import TrackListItem


@dataclass(frozen=True, slots=True)
class PlaylistSummary:
    id: int
    name: str
    track_count: int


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
        with self.database.session() as session:
            existing = session.scalar(select(Playlist).where(Playlist.name_key == key))
            if existing is not None:
                raise ValueError(f'A playlist named "{cleaned}" already exists.')
            playlist = Playlist(name=cleaned, name_key=key, description=description)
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

    def list_playlists(self) -> list[PlaylistSummary]:
        with self.database.session() as session:
            rows = session.execute(
                select(Playlist.id, Playlist.name, func.count(PlaylistTrack.id))
                .outerjoin(PlaylistTrack, PlaylistTrack.playlist_id == Playlist.id)
                .group_by(Playlist.id)
                .order_by(Playlist.name.collate("NOCASE"))
            ).all()
            return [PlaylistSummary(int(row[0]), str(row[1]), int(row[2])) for row in rows]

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
