"""Offline movie metadata extraction from filenames and local Kodi-style NFO files."""

from __future__ import annotations

import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("meloreel.cinema.metadata")

SUPPORTED_VIDEO_EXTENSIONS = frozenset({
    ".mp4", ".m4v", ".mkv", ".avi", ".mov", ".wmv", ".webm",
    ".mpg", ".mpeg", ".mpe", ".ts", ".m2ts", ".mts", ".3gp",
    ".ogv", ".vob", ".flv",
})
METADATA_PIPELINE_VERSION = 1
_MAX_NFO_BYTES = 1 * 1024 * 1024
_MAX_POSTER_BYTES = 20 * 1024 * 1024
_IMAGE_SIGNATURES = {
    ".jpg": lambda data: data.startswith(b"\xff\xd8\xff"),
    ".jpeg": lambda data: data.startswith(b"\xff\xd8\xff"),
    ".png": lambda data: data.startswith(b"\x89PNG\r\n\x1a\n"),
    ".webp": lambda data: data.startswith(b"RIFF") and data[8:12] == b"WEBP",
}

_YEAR_PATTERN = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_QUALITY_PATTERN = re.compile(
    r"\b(?:\d{3,4}x\d{3,4}|360p|480p|576p|720p|1080p|1440p|2160p|4320p|4k|8k|"
    r"bluray|blu-ray|brrip|bdrip|webrip|web-dl|webdl|hdtv|dvdrip|dvd|"
    r"hdr10?\+?|dolby[ ._-]?vision|x26[45]|h26[45]|hevc|av1|avc|"
    r"aac|ac3|eac3|dts(?:-hd)?|truehd|proper|repack|remux|extended|"
    r"directors[ ._-]?cut|limited|internal|yify|yts)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class MovieMetadata:
    title: str
    year: int | None = None
    overview: str | None = None
    runtime_seconds: float | None = None
    genres: tuple[str, ...] = ()
    external_id: str | None = None
    poster_source: Path | None = None


class MovieMetadataExtractor:
    """Read metadata without contacting a remote service or changing source files."""

    @property
    def supported_extensions(self) -> frozenset[str]:
        return SUPPORTED_VIDEO_EXTENSIONS

    def extract(self, movie_path: Path) -> MovieMetadata:
        path = movie_path.expanduser().resolve()
        title, year = parse_movie_filename(path.stem)
        nfo = self._find_nfo(path)
        nfo_data = self._read_nfo(nfo) if nfo else {}

        title = _clean_text(nfo_data.get("title")) or title or path.stem
        year = _parse_year(nfo_data.get("year")) or year
        runtime = _parse_runtime(nfo_data.get("runtime"))
        overview = _clean_text(nfo_data.get("overview"))
        genres = tuple(dict.fromkeys(
            genre for genre in (_clean_text(item) for item in nfo_data.get("genres", [])) if genre
        ))
        poster = self._resolve_local_poster(path, nfo_data.get("thumb"))
        external_id = _clean_text(nfo_data.get("external_id"))

        return MovieMetadata(
            title=title,
            year=year,
            overview=overview,
            runtime_seconds=runtime,
            genres=genres,
            external_id=external_id,
            poster_source=poster,
        )

    def sidecar_signature(self, movie_path: Path) -> str:
        """Hash sidecar existence, size and mtime so sidecar edits trigger re-indexing."""
        parts: list[str] = []
        for candidate in self._sidecar_candidates(movie_path):
            try:
                stat = candidate.stat()
                parts.append(f"{candidate.name.casefold()}:{stat.st_size}:{stat.st_mtime_ns}")
            except OSError:
                parts.append(f"{candidate.name.casefold()}:missing")
        return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()

    def _sidecar_candidates(self, movie_path: Path) -> list[Path]:
        stem = movie_path.stem
        parent = movie_path.parent
        candidates = [
            movie_path.with_suffix(".nfo"),
            parent / f"{stem}-poster.jpg",
            parent / f"{stem}.jpg",
            parent / f"{stem}.jpeg",
            parent / f"{stem}.png",
            parent / f"{stem}.webp",
            parent / "poster.jpg",
            parent / "poster.png",
            parent / "poster.webp",
            parent / "folder.jpg",
            parent / "cover.jpg",
            parent / "cover.png",
            parent / "movie.nfo",
        ]
        return list(dict.fromkeys(candidates))

    def _find_nfo(self, movie_path: Path) -> Path | None:
        for candidate in (movie_path.with_suffix(".nfo"), movie_path.parent / "movie.nfo"):
            if candidate.is_file():
                return candidate
        return None

    def _read_nfo(self, nfo_path: Path) -> dict[str, object]:
        try:
            if nfo_path.stat().st_size > _MAX_NFO_BYTES:
                logger.warning("Ignoring oversized movie NFO: %s", nfo_path)
                return {}
            payload = nfo_path.read_bytes()
            upper = payload.upper()
            # NFO is local input. Reject DTD/entity declarations before parsing.
            if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
                logger.warning("Ignoring NFO containing document type/entity declarations: %s", nfo_path)
                return {}
            root = ET.fromstring(payload)
        except (OSError, ET.ParseError, ValueError) as exc:
            logger.warning("Could not parse movie NFO %s: %s", nfo_path, exc)
            return {}

        def first_text(*names: str) -> str | None:
            for name in names:
                node = root.find(f".//{name}")
                if node is not None and node.text:
                    return node.text.strip()
            return None

        genres = [
            node.text.strip()
            for node in root.findall(".//genre")
            if node.text and node.text.strip()
        ]
        thumb = first_text("thumb")
        external_id = None
        for node in root.findall(".//uniqueid"):
            if node.text and node.text.strip():
                kind = (node.attrib.get("type") or "").casefold()
                if kind in {"tmdb", "imdb", "tvdb"}:
                    external_id = f"{kind}:{node.text.strip()}"
                    break

        return {
            "title": first_text("title"),
            "year": first_text("year", "premiered"),
            "runtime": first_text("runtime"),
            "overview": first_text("plot", "outline", "description"),
            "genres": genres,
            "thumb": thumb,
            "external_id": external_id,
        }

    def _resolve_local_poster(self, movie_path: Path, nfo_thumb: object) -> Path | None:
        candidates: list[Path] = []
        if isinstance(nfo_thumb, str) and nfo_thumb.strip():
            raw = nfo_thumb.strip()
            if not raw.casefold().startswith(("http://", "https://")):
                thumb_path = Path(raw)
                if not thumb_path.is_absolute():
                    thumb_path = movie_path.parent / thumb_path
                candidates.append(thumb_path)
        candidates.extend([
            movie_path.with_name(f"{movie_path.stem}-poster.jpg"),
            movie_path.with_suffix(".jpg"),
            movie_path.with_suffix(".jpeg"),
            movie_path.with_suffix(".png"),
            movie_path.with_suffix(".webp"),
            movie_path.parent / "poster.jpg",
            movie_path.parent / "poster.png",
            movie_path.parent / "poster.webp",
            movie_path.parent / "folder.jpg",
            movie_path.parent / "cover.jpg",
            movie_path.parent / "cover.png",
        ])
        for candidate in candidates:
            try:
                resolved = candidate.expanduser().resolve()
                if not resolved.is_file() or resolved.stat().st_size > _MAX_POSTER_BYTES:
                    continue
                extension = resolved.suffix.casefold()
                signature_check = _IMAGE_SIGNATURES.get(extension)
                if signature_check is None:
                    continue
                with resolved.open("rb") as stream:
                    header = stream.read(16)
                if signature_check(header):
                    return resolved
            except OSError:
                continue
        return None


def parse_movie_filename(filename_stem: str) -> tuple[str, int | None]:
    """Conservatively derive a display title/year from common release filenames."""
    text = filename_stem.replace("_", " ").replace(".", " ")
    text = re.sub(r"\s+", " ", text).strip()

    year: int | None = None
    match = re.search(r"[\[(]((?:19|20)\d{2})[\])]?", text)
    if match:
        year = int(match.group(1))
        text = text[:match.start()]
    else:
        for match in _YEAR_PATTERN.finditer(text):
            candidate = int(match.group(1))
            trailing = text[match.end():]
            is_resolution = re.match(r"\s*x\s*\d{3,4}\b", trailing, flags=re.IGNORECASE)
            # Avoid interpreting a bare year-like title token or 1920x1080
            # resolution dimensions as the release year. Try later year tokens too.
            if match.start() > 0 and not is_resolution:
                year = candidate
                text = text[:match.start()]
                break

    text = _QUALITY_PATTERN.sub(" ", text)
    text = re.sub(r"\[[^\]]*(?:proper|repack|yify|yts|1080p|720p)[^\]]*\]", " ", text, flags=re.I)
    text = re.sub(r"\s*[-–—]+\s*$", "", text)
    text = re.sub(r"\s+", " ", text).strip(" -_.[]()")
    return text or filename_stem, year


def _clean_text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split()).strip()
    return cleaned or None


def _parse_year(value: object) -> int | None:
    if value is None:
        return None
    match = _YEAR_PATTERN.search(str(value))
    if not match:
        return None
    year = int(match.group(1))
    return year if 1888 <= year <= 2100 else None


def _parse_runtime(value: object) -> float | None:
    if value is None:
        return None
    raw = str(value).strip().casefold()
    raw = re.sub(r"\s*(?:minutes?|mins?|min)\s*$", "", raw)
    try:
        numeric = float(raw)
    except (TypeError, ValueError):
        return None
    if numeric <= 0:
        return None
    # Kodi NFO runtime is expressed in minutes.
    return numeric * 60.0 if numeric < 1000 else numeric


class MovieArtworkStore:
    """Copy validated local posters into MeloReel's content-addressed cache."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory.expanduser().resolve()
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, source: Path | None) -> Path | None:
        if source is None:
            return None
        try:
            size = source.stat().st_size
            if size <= 0 or size > _MAX_POSTER_BYTES:
                return None
            extension = source.suffix.casefold()
            signature_check = _IMAGE_SIGNATURES.get(extension)
            if signature_check is None:
                return None
            data = source.read_bytes()
            if not signature_check(data[:16]):
                return None
        except OSError:
            return None

        digest = hashlib.sha256(data).hexdigest()
        normalised_extension = ".jpg" if extension == ".jpeg" else extension
        destination = self.directory / f"{digest}{normalised_extension}"
        if not destination.exists():
            temporary = destination.with_suffix(destination.suffix + ".tmp")
            temporary.write_bytes(data)
            temporary.replace(destination)
        return destination
