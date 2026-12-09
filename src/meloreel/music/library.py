"""Music library scanning and database persistence."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable, Protocol

from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from meloreel.database.connection import Database
from meloreel.core.library_relocation import (
    LibraryRelocationResult,
    relocate_library_location,
)
from meloreel.database.models import Album, Artist, Genre, LibraryLocation, Track, TrackGenre
from meloreel.music.artwork import ArtworkStore
from meloreel.music.genres.resolver import GenreResolver
from meloreel.music.genres.taxonomy import normalise_key
from meloreel.music.metadata import (
    METADATA_PIPELINE_VERSION,
    AudioMetadata,
    TinyTagMetadataExtractor,
)

logger = logging.getLogger("meloreel.music.library")


class MetadataExtractor(Protocol):
    @property
    def supported_extensions(self) -> frozenset[str]: ...

    def extract(self, path: Path) -> AudioMetadata: ...


@dataclass(frozen=True, slots=True)
class ScanProgress:
    current: int
    total: int
    path: Path


@dataclass(frozen=True, slots=True)
class ScanResult:
    location_id: int
    files_found: int
    files_added: int
    files_updated: int
    files_unchanged: int
    files_failed: int
    errors: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TrackListItem:
    id: int
    title: str
    artist: str
    album: str
    genres: str
    duration_seconds: float | None
    path: str
    artwork_path: str | None
    mime_type: str | None
    codec: str | None
    genre_tooltip: str | None = None
    album_artist: str | None = None
    release_year: int | None = None
    disc_number: int | None = None
    track_number: int | None = None


class MusicLibraryService:
    """Use cases for registering folders, scanning files and browsing tracks."""

    def __init__(
        self,
        database: Database,
        artwork_directory: Path,
        *,
        metadata_extractor: MetadataExtractor | None = None,
        genre_resolver: GenreResolver | None = None,
    ) -> None:
        self.database = database
        self.artwork_store = ArtworkStore(artwork_directory)
        self.metadata_extractor = metadata_extractor or TinyTagMetadataExtractor()
        self.genre_resolver = genre_resolver or GenreResolver()

    def add_location(self, directory: Path) -> int:
        """Register a music root. Parent/child roots are rejected to avoid duplicates."""

        try:
            root = directory.expanduser().resolve(strict=True)
        except OSError as exc:
            raise ValueError(f"The selected folder does not exist: {directory}") from exc
        if not root.is_dir():
            raise ValueError(f"The selected path is not a folder: {root}")

        root_text = str(root)
        with self.database.session() as session:
            existing_locations = list(
                session.scalars(select(LibraryLocation).where(LibraryLocation.media_type == "music"))
            )
            for existing in existing_locations:
                existing_path = Path(existing.path)
                try:
                    overlaps = root == existing_path or root.is_relative_to(existing_path) or existing_path.is_relative_to(root)
                except (OSError, ValueError):
                    overlaps = root_text.casefold() == existing.path.casefold()
                if overlaps:
                    if root_text.casefold() == existing.path.casefold():
                        return existing.id
                    raise ValueError(
                        "This folder overlaps an existing music library location. "
                        "Register either the parent folder or the subfolder, not both."
                    )

            location = LibraryLocation(path=root_text, media_type="music")
            session.add(location)
            session.flush()
            return location.id

    def relocate_location(
        self, location_id: int, directory: Path
    ) -> LibraryRelocationResult:
        """Update a moved music root while preserving indexed track IDs."""

        return relocate_library_location(
            self.database,
            location_id=location_id,
            new_directory=directory,
            media_type="music",
            record_model=Track,
            supported_extensions=self.metadata_extractor.supported_extensions,
        )

    def list_locations(self) -> list[tuple[int, str]]:
        with self.database.session() as session:
            locations = session.scalars(
                select(LibraryLocation)
                .where(LibraryLocation.media_type == "music", LibraryLocation.is_enabled.is_(True))
                .order_by(LibraryLocation.path)
            ).all()
            return [(location.id, location.path) for location in locations]

    def list_tracks(self, *, location_id: int | None = None) -> list[TrackListItem]:
        statement = (
            select(Track)
            .options(
                joinedload(Track.artist),
                joinedload(Track.album).joinedload(Album.artist),
                selectinload(Track.track_genres).joinedload(TrackGenre.genre),
            )
            .where(Track.is_available.is_(True))
            .order_by(Track.title.collate("NOCASE"), Track.path)
        )
        if location_id is not None:
            statement = statement.where(Track.library_location_id == location_id)

        with self.database.session() as session:
            tracks = session.scalars(statement).unique().all()
            return [self._to_track_list_item(track) for track in tracks]

    def list_tracks_by_ids(self, track_ids: tuple[int, ...] | list[int]) -> list[TrackListItem]:
        """Load available tracks in the supplied ID order, preserving repeated entries."""

        ordered_ids = list(track_ids)
        if not ordered_ids:
            return []
        if any(
            isinstance(track_id, bool) or not isinstance(track_id, int) or track_id <= 0
            for track_id in ordered_ids
        ):
            raise ValueError("track_ids must contain positive integers")

        unique_ids = list(dict.fromkeys(ordered_ids))
        found: dict[int, TrackListItem] = {}
        with self.database.session() as session:
            # Stay below SQLite's bind parameter limit even for large saved queues.
            for offset in range(0, len(unique_ids), 500):
                chunk = unique_ids[offset:offset + 500]
                statement = (
                    select(Track)
                    .options(
                        joinedload(Track.artist),
                        joinedload(Track.album).joinedload(Album.artist),
                        selectinload(Track.track_genres).joinedload(TrackGenre.genre),
                    )
                    .where(Track.id.in_(chunk), Track.is_available.is_(True))
                )
                tracks = session.scalars(statement).unique().all()
                found.update(
                    (track.id, self._to_track_list_item(track)) for track in tracks
                )
        return [found[track_id] for track_id in ordered_ids if track_id in found]

    @staticmethod
    def _to_track_list_item(track: Track) -> TrackListItem:
        """Convert one fully loaded database row into the immutable UI snapshot."""

        return TrackListItem(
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
            album_artist=(
                track.album.artist.name
                if track.album and track.album.artist
                else (track.artist.name if track.artist else None)
            ),
            release_year=(
                track.album.release_year
                if track.album and track.album.release_year is not None
                else track.release_year
            ),
            disc_number=track.disc_number,
            track_number=track.track_number,
            genre_tooltip="\n".join(
                f"{link.genre.name}: {link.source}"
                + (f" (relative model score: {link.confidence:.2f})" if link.confidence is not None else "")
                + (f" · {link.model_id}" if link.model_id else "")
                for link in sorted(track.track_genres, key=lambda item: item.genre.name.casefold())
            ) or None,
        )

    def scan_location(
        self,
        location_id: int,
        *,
        progress: Callable[[ScanProgress], None] | None = None,
    ) -> ScanResult:
        """Scan a registered folder and upsert metadata for supported audio files."""

        with self.database.session() as session:
            location = session.get(LibraryLocation, location_id)
            if location is None or location.media_type != "music":
                raise ValueError(f"Music library location {location_id} does not exist.")
            root = Path(location.path)
            if not root.is_dir():
                raise ValueError(f"Music library folder is unavailable: {root}")

            files, discovery_errors = self._discover_files(root)
            seen_paths: set[str] = set()
            errors = list(discovery_errors)
            added = updated = unchanged = failed = 0
            total = len(files)

            for index, path in enumerate(files, start=1):
                path_text = str(path)
                seen_paths.add(path_text)
                try:
                    stat = path.stat()
                    existing = session.scalar(select(Track).where(Track.path == path_text))
                    file_size = stat.st_size
                    modified_at_ns = stat.st_mtime_ns

                    if (
                        existing is not None
                        and existing.file_size == file_size
                        and existing.modified_at_ns == modified_at_ns
                        and existing.metadata_version == METADATA_PIPELINE_VERSION
                    ):
                        existing.is_available = True
                        unchanged += 1
                    else:
                        metadata = self.metadata_extractor.extract(path)
                        is_new = existing is None
                        self._upsert_track(
                            session,
                            location_id=location_id,
                            path=path,
                            file_size=file_size,
                            modified_at_ns=modified_at_ns,
                            metadata=metadata,
                            existing=existing,
                        )
                        if is_new:
                            added += 1
                        else:
                            updated += 1
                except Exception as exc:  # One corrupt tag must not abort an entire library scan.
                    failed += 1
                    message = f"{path}: {type(exc).__name__}: {exc}"
                    errors.append(message)
                    logger.warning("Could not index audio file %s: %s", path, exc)

                if progress is not None:
                    progress(ScanProgress(index, total, path))

            # Do not mark any records missing if directory traversal itself was incomplete.
            if not discovery_errors:
                for track in session.scalars(
                    select(Track).where(Track.library_location_id == location_id)
                ):
                    if track.path not in seen_paths:
                        track.is_available = False

            location.last_scanned_at = datetime.now(UTC)
            return ScanResult(
                location_id=location_id,
                files_found=total,
                files_added=added,
                files_updated=updated,
                files_unchanged=unchanged,
                files_failed=failed,
                errors=tuple(errors),
            )

    def _discover_files(self, root: Path) -> tuple[list[Path], list[str]]:
        supported = {extension.casefold() for extension in self.metadata_extractor.supported_extensions}
        found: list[Path] = []
        errors: list[str] = []

        def on_walk_error(error: OSError) -> None:
            errors.append(str(error))
            logger.warning("Could not read part of music library: %s", error)

        for current_root, directory_names, file_names in os.walk(root, onerror=on_walk_error, followlinks=False):
            directory_names[:] = [name for name in directory_names if not (Path(current_root) / name).is_symlink()]
            for filename in file_names:
                candidate = Path(current_root) / filename
                if candidate.suffix.casefold() in supported and not candidate.is_symlink():
                    found.append(candidate.resolve())

        found.sort(key=lambda item: str(item).casefold())
        return found, errors

    def _upsert_track(
        self,
        session,
        *,
        location_id: int,
        path: Path,
        file_size: int,
        modified_at_ns: int,
        metadata: AudioMetadata,
        existing: Track | None,
    ) -> None:
        artist = self._get_or_create_artist(session, metadata.artist)
        album_artist = self._get_or_create_artist(
            session, metadata.album_artist or metadata.artist
        )

        album = None
        if metadata.album:
            album_key = f"{album_artist.name_key if album_artist else ''}::{normalise_key(metadata.album)}"
            album = session.scalar(select(Album).where(Album.identity_key == album_key))
            if album is None:
                album = Album(
                    title=metadata.album,
                    identity_key=album_key,
                    artist_id=album_artist.id if album_artist else None,
                    release_year=_year(metadata.year),
                )
                session.add(album)
                session.flush()
            elif album.release_year is None:
                album.release_year = _year(metadata.year)

        art_path = self.artwork_store.save(metadata.artwork_bytes, metadata.artwork_mime_type)
        if album is not None and album.artwork_path is None and art_path is not None:
            album.artwork_path = str(art_path)
        track_art_path = str(art_path) if art_path is not None and album is None else None

        if existing is None:
            track = Track(
                library_location_id=location_id,
                path=str(path),
                file_size=file_size,
                modified_at_ns=modified_at_ns,
                metadata_version=METADATA_PIPELINE_VERSION,
                title=metadata.title or path.stem,
                artist_id=artist.id if artist else None,
                album_id=album.id if album else None,
                artwork_path=track_art_path,
            )
            session.add(track)
            session.flush()
        else:
            track = existing
            track.library_location_id = location_id
            track.file_size = file_size
            track.modified_at_ns = modified_at_ns
            track.metadata_version = METADATA_PIPELINE_VERSION
            track.title = metadata.title or path.stem
            track.artist_id = artist.id if artist else None
            track.album_id = album.id if album else None
            track.artwork_path = track_art_path
            track.track_genres.clear()
            session.flush()

        track.duration_seconds = metadata.duration_seconds
        track.track_number = metadata.track_number
        track.disc_number = metadata.disc_number
        track.release_year = _year(metadata.year)
        track.bitrate_kbps = metadata.bitrate_kbps
        track.sample_rate_hz = metadata.sample_rate_hz
        track.channels = metadata.channels
        track.codec = metadata.codec
        track.mime_type = metadata.mime_type
        track.is_lossless = metadata.is_lossless
        track.comment = metadata.comment
        track.is_available = True
        # Audio metadata changed, so any prior model result is no longer trustworthy.
        track.genre_classification_status = None
        track.genre_model_id = None
        track.genre_classified_at = None
        track.genre_classification_error = None

        for display_name, genre_key in self.genre_resolver.resolve_embedded(metadata.genre):
            genre = session.scalar(select(Genre).where(Genre.name_key == genre_key))
            if genre is None:
                genre = Genre(name=display_name, name_key=genre_key)
                session.add(genre)
                session.flush()
            track.track_genres.append(TrackGenre(genre=genre, source="embedded"))

    @staticmethod
    def _get_or_create_artist(session, name: str | None) -> Artist | None:
        if not name:
            return None
        key = normalise_key(name)
        artist = session.scalar(select(Artist).where(Artist.name_key == key))
        if artist is None:
            artist = Artist(name=name, name_key=key)
            session.add(artist)
            session.flush()
        return artist


def _year(value: str | None) -> int | None:
    if not value:
        return None
    match = re.search(r"\b(19\d{2}|20\d{2}|21\d{2})\b", value)
    return int(match.group(1)) if match else None
