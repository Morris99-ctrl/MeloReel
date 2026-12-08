"""Background worker for read-only Cinema library audits."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from meloreel.cinema.library_audit import (
    MovieLibraryAuditReport,
    MovieLibraryAuditService,
)
from meloreel.database.connection import Database


class MovieLibraryAuditSignals(QObject):
    progress = Signal(object)
    finished = Signal(object)
    failed = Signal(str)


class MovieLibraryAuditWorker(QRunnable):
    def __init__(self, database: Database) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.service = MovieLibraryAuditService(database)
        self.signals = MovieLibraryAuditSignals()

    @Slot()
    def run(self) -> None:
        try:
            report: MovieLibraryAuditReport = self.service.run(
                progress=self.signals.progress.emit
            )
        except Exception as exc:  # Relay errors to the GUI thread.
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.signals.finished.emit(report)
