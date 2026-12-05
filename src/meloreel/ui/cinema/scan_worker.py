"""Background worker for movie-library folder scans."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from meloreel.cinema.library import MovieLibraryService, MovieScanProgress, MovieScanResult


class MovieScanSignals(QObject):
    progress = Signal(object)
    finished = Signal(object)
    failed = Signal(str)


class MovieScanWorker(QRunnable):
    def __init__(self, service: MovieLibraryService, location_id: int) -> None:
        super().__init__()
        self.service = service
        self.location_id = int(location_id)
        self.signals = MovieScanSignals()
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        try:
            result = self.service.scan_location(
                self.location_id,
                progress=lambda item: self.signals.progress.emit(item),
            )
            self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
