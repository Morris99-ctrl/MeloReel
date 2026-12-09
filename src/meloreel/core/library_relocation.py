"""Safe relocation of registered media-library roots.

A relocation changes only MeloReel's indexed paths. It never moves, renames,
rewrites, or deletes source media.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select

from meloreel.database.connection import Database
from meloreel.database.models import LibraryLocation, Movie, Track


@dataclass(frozen=True, slots=True)
class LibraryRelocationResult:
    """Outcome of remapping one registered library root."""

    location_id: int
    previous_path: str
    current_path: str
    records_updated: int
    files_found: int
    files_missing: int
    files_size_changed: int


def relocate_library_location(
    database: Database,
    *,
    location_id: int,
    new_directory: Path,
    media_type: str,
    record_model: type[Track] | type[Movie],
    supported_extensions: frozenset[str],
) -> LibraryRelocationResult:
    """Remap indexed media paths after a complete library folder has moved.

    The relative directory structure must be preserved. Existing database IDs
    are retained, so playlists, ratings, watch history, and analytics continue
    to reference the same records. Files that do not exist at their expected
    relative paths are retained but marked unavailable.
    """

    if isinstance(location_id, bool) or not isinstance(location_id, int) or location_id <= 0:
        raise ValueError("location_id must be a positive integer.")
    if media_type not in {"music", "movie"}:
        raise ValueError("media_type must be 'music' or 'movie'.")
    expected_model = Track if media_type == "music" else Movie
    if record_model is not expected_model:
        raise ValueError("The media model does not match the library location type.")

    try:
        new_root = new_directory.expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"The selected destination folder is unavailable: {new_directory}") from exc
    if not new_root.is_dir():
        raise ValueError(f"The selected destination is not a folder: {new_root}")

    new_root_text = str(new_root)
    if len(new_root_text) > 2048:
        raise ValueError("The destination folder path is too long for the library database.")

    extensions = frozenset(str(value).casefold() for value in supported_extensions)

    with database.session() as session:
        location = session.get(LibraryLocation, location_id)
        if location is None or location.media_type != media_type:
            raise ValueError(f"The {media_type} library location {location_id} does not exist.")

        try:
            old_root = Path(location.path).expanduser().resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise ValueError("The registered library path cannot be resolved safely.") from exc
        if _normalised_path(old_root) == _normalised_path(new_root):
            raise ValueError("The selected folder is already registered for this library.")
        if _paths_overlap(old_root, new_root):
            raise ValueError(
                "The destination folder must not be inside or contain the current library folder."
            )

        other_locations = session.scalars(
            select(LibraryLocation).where(LibraryLocation.id != location_id)
        ).all()
        for other in other_locations:
            try:
                other_root = Path(other.path).expanduser().resolve(strict=False)
            except (OSError, RuntimeError) as exc:
                raise ValueError(
                    f"Another registered library path cannot be resolved safely: {other.path}"
                ) from exc
            same_path = _normalised_path(other_root) == _normalised_path(new_root)
            same_type_overlap = other.media_type == media_type and _paths_overlap(
                other_root, new_root
            )
            if same_path or same_type_overlap:
                raise ValueError(
                    "The destination folder overlaps another registered library location. "
                    "Choose a separate folder."
                )

        records = list(
            session.scalars(
                select(record_model).where(
                    record_model.library_location_id == location_id
                )
            ).all()
        )
        record_ids = {record.id for record in records}
        existing_paths = {
            _normalised_path(Path(record.path)): record.id
            for record in session.scalars(select(record_model)).all()
            if record.id not in record_ids
        }

        planned_paths: set[str] = set()
        remapped: list[tuple[Any, Path, bool, os.stat_result | None]] = []
        files_found = 0
        files_missing = 0
        files_size_changed = 0

        for record in records:
            try:
                indexed_path = Path(record.path).expanduser().resolve(strict=False)
                relative_path = indexed_path.relative_to(old_root)
            except (OSError, RuntimeError) as exc:
                raise ValueError(
                    f"Indexed media path cannot be resolved safely: {record.path}"
                ) from exc
            except ValueError as exc:
                raise ValueError(
                    f"Indexed media path is outside its registered folder: {record.path}"
                ) from exc

            if not relative_path.parts:
                raise ValueError(f"Invalid indexed media file path: {record.path}")

            destination = new_root / relative_path
            destination_text = str(destination)
            if len(destination_text) > 4096:
                raise ValueError(
                    f"The relocated media path exceeds the database limit: {destination_text}"
                )

            destination_key = _normalised_path(destination)
            if destination_key in planned_paths:
                raise ValueError("Multiple indexed records resolve to the same destination path.")
            planned_paths.add(destination_key)

            conflicting_id = existing_paths.get(destination_key)
            if conflicting_id is not None:
                raise ValueError(
                    "A destination file is already indexed by another media record. "
                    "Resolve the duplicate library entry before relocating this folder."
                )

            stat_result = _safe_media_stat(
                destination,
                new_root,
                extensions,
            )
            is_available = stat_result is not None
            if is_available:
                files_found += 1
                if stat_result.st_size != record.file_size:
                    files_size_changed += 1
            else:
                files_missing += 1

            remapped.append((record, destination, is_available, stat_result))

        if records and files_found == 0:
            raise ValueError(
                "No indexed media files were found at their expected relative paths in "
                "the selected destination. The registered library was not changed. "
                "Check that you selected the correct folder and preserved its internal structure."
            )

        # Apply the complete mapping only after every path has passed validation.
        for record, destination, is_available, stat_result in remapped:
            record.path = str(destination)
            record.is_available = is_available
            if stat_result is not None and stat_result.st_size == record.file_size:
                # A same-size move is treated as the same media file. Refresh its
                # timestamp so a normal scan can skip unchanged metadata safely.
                record.modified_at_ns = stat_result.st_mtime_ns

        previous_path = location.path
        location.path = new_root_text
        location.last_scanned_at = None
        session.flush()

        return LibraryRelocationResult(
            location_id=location_id,
            previous_path=previous_path,
            current_path=new_root_text,
            records_updated=len(records),
            files_found=files_found,
            files_missing=files_missing,
            files_size_changed=files_size_changed,
        )


def _normalised_path(path: Path) -> str:
    """Return an OS-aware comparison key for filesystem paths."""

    return os.path.normcase(os.path.normpath(str(path)))


def _paths_overlap(left: Path, right: Path) -> bool:
    """Return whether either path is equal to or nested inside the other."""

    left_key = _normalised_path(left)
    right_key = _normalised_path(right)
    if left_key == right_key:
        return True
    try:
        return left.is_relative_to(right) or right.is_relative_to(left)
    except (OSError, ValueError):
        separator = os.sep
        return left_key.startswith(right_key.rstrip(separator) + separator) or right_key.startswith(
            left_key.rstrip(separator) + separator
        )


def _safe_media_stat(
    candidate: Path,
    library_root: Path,
    supported_extensions: frozenset[str],
) -> os.stat_result | None:
    """Inspect a regular supported media file without following file symlinks."""

    if candidate.suffix.casefold() not in supported_extensions:
        return None

    current = library_root
    for part in candidate.relative_to(library_root).parts[:-1]:
        current = current / part
        if _is_link_or_junction(current):
            return None

    try:
        if _is_link_or_junction(candidate) or not candidate.is_file():
            return None
        resolved_candidate = candidate.resolve(strict=True)
        if not resolved_candidate.is_relative_to(library_root):
            return None
        return resolved_candidate.stat()
    except (OSError, RuntimeError):
        return None


def _is_link_or_junction(path: Path) -> bool:
    """Reject filesystem links that could escape the selected library root."""

    is_junction = getattr(path, "is_junction", None)
    return path.is_symlink() or bool(is_junction and is_junction())
