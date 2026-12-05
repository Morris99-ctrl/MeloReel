"""Offline-first movie library, metadata and watch-history services."""

from meloreel.cinema.library import MovieLibraryService
from meloreel.cinema.metadata import MovieMetadataExtractor
from meloreel.cinema.watch_history import MovieWatchService

__all__ = ["MovieLibraryService", "MovieMetadataExtractor", "MovieWatchService"]
