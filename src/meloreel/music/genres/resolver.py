"""Resolve embedded genre tags into canonical genre labels."""

from __future__ import annotations

import re

from meloreel.music.genres.taxonomy import canonical_genre

_SPLIT_PATTERN = re.compile(r"\s*[,;|/]\s*")


class GenreResolver:
    """Normalise tags already present in files; ML classification comes later."""

    def resolve_embedded(self, raw_value: str | None) -> list[tuple[str, str]]:
        if not raw_value:
            return []

        resolved: dict[str, str] = {}
        for part in _SPLIT_PATTERN.split(raw_value):
            canonical = canonical_genre(part)
            if canonical is not None:
                display, key = canonical
                resolved.setdefault(key, display)
        return [(display, key) for key, display in resolved.items()]
