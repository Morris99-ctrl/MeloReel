"""Content-addressed local cache for embedded album artwork."""

from __future__ import annotations

import hashlib
from pathlib import Path

_MIME_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
}
_MAX_ARTWORK_BYTES = 20 * 1024 * 1024


class ArtworkStore:
    """Save embedded artwork under a stable hash, never touching the audio file."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory.expanduser().resolve()
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, data: bytes | None, mime_type: str | None) -> Path | None:
        if not data:
            return None
        if len(data) > _MAX_ARTWORK_BYTES:
            raise ValueError("Embedded artwork exceeds the 20 MB safety limit.")

        extension = _MIME_EXTENSIONS.get((mime_type or "").lower())
        if extension is None:
            # Validate common signatures before assigning a fallback extension.
            if data.startswith(b"\xff\xd8\xff"):
                extension = ".jpg"
            elif data.startswith(b"\x89PNG\r\n\x1a\n"):
                extension = ".png"
            elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
                extension = ".webp"
            else:
                return None

        digest = hashlib.sha256(data).hexdigest()
        destination = self.directory / f"{digest}{extension}"
        if not destination.exists():
            temporary = destination.with_suffix(destination.suffix + ".tmp")
            temporary.write_bytes(data)
            temporary.replace(destination)
        return destination
