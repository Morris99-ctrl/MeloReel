"""Small, deterministic genre taxonomy used for tag normalisation."""

from __future__ import annotations

import re
import unicodedata

_ALIASES = {
    "hip hop": "Hip-Hop",
    "hip-hop": "Hip-Hop",
    "hiphop": "Hip-Hop",
    "r and b": "R&B",
    "rnb": "R&B",
    "rhythm and blues": "R&B",
    "afro beat": "Afrobeats",
    "afrobeats": "Afrobeats",
    "k pop": "K-Pop",
    "k-pop": "K-Pop",
    "j pop": "J-Pop",
    "j-pop": "J-Pop",
    "edm": "Electronic Dance Music",
}


def normalise_key(value: str) -> str:
    """Return a stable case/spacing/punctuation-insensitive identity key."""

    decomposed = unicodedata.normalize("NFKD", value)
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", without_marks.casefold()).strip()


def canonical_genre(value: str) -> tuple[str, str] | None:
    """Return a display name and identity key, or None for an empty placeholder."""

    cleaned = " ".join(value.strip().split())
    if not cleaned or normalise_key(cleaned) in {"unknown", "none", "n a", "not set"}:
        return None

    key = normalise_key(cleaned)
    display = _ALIASES.get(key, cleaned)
    return display, normalise_key(display)
