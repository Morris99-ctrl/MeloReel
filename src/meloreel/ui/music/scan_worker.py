"""Qt worker wrapper for background music library scans."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal

from meloreel.music.library import MusicLibraryService, ScanProgress, ScanResult


class ScanSignals(QObject):
    progress = Signal(object)
    finished = Signal(object)
    failed = Signal(str)


class ScanWorker(QRunnable):
    def __init__(self, service: MusicLibraryService, location_id: int) -> None:
        super().__init__()
        self.service = service
        self.location_id = location_id
        # The page keeps the Python wrapper alive until its completion signal is handled.
        self.setAutoDelete(False)
        self.signals = ScanSignals()

    def run(self) -> None:
        try:
            result: ScanResult = self.service.scan_location(
                self.location_id,
                progress=self.signals.progress.emit,
            )
        except Exception as exc:  # Error is relayed to the GUI thread.
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.signals.finished.emit(result)
