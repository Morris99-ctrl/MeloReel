"""Read-only health checks for the local music library."""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from meloreel.database.connection import Database
from meloreel.database.models import Album, Track, TrackGenre


@dataclass(frozen=True, slots=True)
class LibraryAuditTrack:
    id: int
    title: str
    artist: str
    album: str
    path: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class LibraryAuditIssue:
    track_id: int
    title: str
    artist: str
    path: str
    category: str
    detail: str


@dataclass(frozen=True, slots=True)
class DuplicateFileGroup:
    sha256: str
    size_bytes: int
    tracks: tuple[LibraryAuditTrack, ...]


@dataclass(frozen=True, slots=True)
class LibraryAuditProgress:
    completed: int
    total: int
    path: str


@dataclass(frozen=True, slots=True)
class LibraryAuditReport:
    total_tracks: int
    available_tracks: int
    unavailable_tracks: int
    files_checked: int
    files_hashed: int
    duplicate_groups: tuple[DuplicateFileGroup, ...]
    issues: tuple[LibraryAuditIssue, ...]

    @property
    def issue_counts(self) -> dict[str, int]:
        return dict(Counter(issue.category for issue in self.issues))

    @property
    def duplicate_file_count(self) -> int:
        return sum(len(group.tracks) for group in self.duplicate_groups)

    @property
    def issue_count(self) -> int:
        return len(self.issues)


class MusicLibraryAuditService:
    """Inspect indexed music and local files without modifying either."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def run(
        self,
        *,
        progress: Callable[[LibraryAuditProgress], None] | None = None,
    ) -> LibraryAuditReport:
        """Build a read-only report, hashing only same-size file candidates.

        Exact duplicate detection uses SHA-256 over file bytes. Files are read in
        chunks and are never renamed, moved, edited or deleted. Hashing same-size
        candidates avoids reading every file in a large library.
        """

        with self.database.session() as session:
            tracks = session.scalars(
                select(Track)
                .options(
                    joinedload(Track.artist),
                    joinedload(Track.album).joinedload(Album.artist),
                    selectinload(Track.track_genres).joinedload(TrackGenre.genre),
                )
                .order_by(Track.title.collate("NOCASE"), Track.path)
            ).unique().all()

            snapshots: list[tuple[LibraryAuditTrack, bool, bool]] = []
            issues: list[LibraryAuditIssue] = []
            size_buckets: dict[int, list[LibraryAuditTrack]] = defaultdict(list)
            files_checked = 0
            unavailable_tracks = 0

            for index, track in enumerate(tracks, start=1):
                artist = track.artist.name if track.artist else "Unknown Artist"
                album = track.album.title if track.album else "Unknown Album"
                snapshot = LibraryAuditTrack(
                    id=track.id,
                    title=track.title,
                    artist=artist,
                    album=album,
                    path=track.path,
                    size_bytes=track.file_size,
                )
                available = bool(track.is_available)
                if not available:
                    unavailable_tracks += 1
                    issues.append(
                        LibraryAuditIssue(
                            track.id, track.title, artist, track.path,
                            "unavailable_entry",
                            "The database currently marks this track unavailable.",
                        )
                    )

                def add_issue(category: str, detail: str) -> None:
                    issues.append(
                        LibraryAuditIssue(
                            track.id, track.title, artist, track.path, category, detail
                        )
                    )

                if not track.title.strip():
                    add_issue("missing_title", "Track title is empty.")
                elif Path(track.path).stem.casefold() == track.title.strip().casefold():
                    add_issue(
                        "filename_title",
                        "Title matches the filename and may be a filename fallback.",
                    )
                if track.artist_id is None:
                    add_issue("missing_artist", "Artist metadata is missing.")
                if track.album_id is None:
                    add_issue("missing_album", "Album metadata is missing.")
                if track.release_year is None and (
                    track.album is None or track.album.release_year is None
                ):
                    add_issue("missing_year", "Release year metadata is missing.")
                if not track.track_genres:
                    add_issue("missing_genre", "No genre is assigned.")
                if track.duration_seconds is None or track.duration_seconds <= 0:
                    add_issue("missing_duration", "A valid duration is not available.")
                if not track.codec:
                    add_issue("missing_codec", "Audio codec metadata is missing.")

                artwork_path = track.artwork_path or (
                    track.album.artwork_path if track.album else None
                )
                if not artwork_path:
                    add_issue("missing_artwork", "No local artwork is assigned.")
                elif not Path(artwork_path).is_file():
                    add_issue(
                        "broken_artwork_reference",
                        "The assigned local artwork file cannot be found.",
                    )

                file_path = Path(track.path)
                actual_size: int | None = None
                exists = False
                try:
                    stat = file_path.stat()
                    exists = file_path.is_file()
                    if exists:
                        actual_size = stat.st_size
                        files_checked += 1
                except OSError:
                    exists = False

                if not exists:
                    if available:
                        add_issue(
                            "file_missing",
                            "The file is not present at its indexed path. A library scan may be needed.",
                        )
                else:
                    if actual_size != track.file_size:
                        add_issue(
                            "file_size_changed",
                            f"Indexed size is {track.file_size:,} bytes; current size is {actual_size:,} bytes.",
                        )
                    size_buckets[actual_size].append(
                        LibraryAuditTrack(
                            id=track.id,
                            title=track.title,
                            artist=artist,
                            album=album,
                            path=track.path,
                            size_bytes=actual_size,
                        )
                    )

                snapshots.append((snapshot, available, exists))
                if progress is not None:
                    progress(LibraryAuditProgress(index, len(tracks), track.path))

        candidates = [
            item
            for bucket in size_buckets.values()
            if len(bucket) > 1
            for item in bucket
        ]
        total_work = len(tracks) + len(candidates)
        hashes: dict[str, list[LibraryAuditTrack]] = defaultdict(list)
        files_hashed = 0

        for index, item in enumerate(candidates, start=1):
            try:
                digest = hashlib.sha256()
                with Path(item.path).open("rb") as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        digest.update(chunk)
                hashes[digest.hexdigest()].append(item)
                files_hashed += 1
            except OSError as exc:
                issues.append(
                    LibraryAuditIssue(
                        item.id,
                        item.title,
                        item.artist,
                        item.path,
                        "file_read_error",
                        f"Could not read file for duplicate checking: {type(exc).__name__}: {exc}",
                    )
                )
            if progress is not None:
                progress(
                    LibraryAuditProgress(
                        len(tracks) + index, total_work, item.path
                    )
                )

        duplicate_groups: list[DuplicateFileGroup] = []
        for digest, group_tracks in hashes.items():
            if len(group_tracks) < 2:
                continue
            ordered = tuple(sorted(group_tracks, key=lambda value: value.path.casefold()))
            duplicate_groups.append(
                DuplicateFileGroup(
                    sha256=digest,
                    size_bytes=ordered[0].size_bytes,
                    tracks=ordered,
                )
            )
            shared_paths = ", ".join(item.path for item in ordered)
            for item in ordered:
                issues.append(
                    LibraryAuditIssue(
                        item.id,
                        item.title,
                        item.artist,
                        item.path,
                        "duplicate_content",
                        f"SHA-256 {digest}; exact content match shared by {len(ordered)} files: {shared_paths}",
                    )
                )

        duplicate_groups.sort(
            key=lambda group: (-len(group.tracks), group.tracks[0].path.casefold())
        )
        issues.sort(
            key=lambda issue: (
                issue.category,
                issue.title.casefold(),
                issue.path.casefold(),
            )
        )
        return LibraryAuditReport(
            total_tracks=len(tracks),
            available_tracks=sum(1 for _snapshot, available, _exists in snapshots if available),
            unavailable_tracks=unavailable_tracks,
            files_checked=files_checked,
            files_hashed=files_hashed,
            duplicate_groups=tuple(duplicate_groups),
            issues=tuple(issues),
        )
