"""Background worker for read-only music library audits."""

from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, Signal

from meloreel.database.connection import Database
from meloreel.music.library_audit import (
    LibraryAuditProgress,
    LibraryAuditReport,
    MusicLibraryAuditService,
)


class LibraryAuditSignals(QObject):
    progress = Signal(object)
    finished = Signal(object)
    failed = Signal(str)


class LibraryAuditWorker(QRunnable):
    def __init__(self, database: Database) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.service = MusicLibraryAuditService(database)
        self.signals = LibraryAuditSignals()

    def run(self) -> None:
        try:
            report: LibraryAuditReport = self.service.run(
                progress=self.signals.progress.emit
            )
        except Exception as exc:  # Relay errors to the GUI thread.
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.signals.finished.emit(report)
