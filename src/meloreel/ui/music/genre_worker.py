"""Background workers for installing and running the local genre model."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal

from meloreel.database.connection import Database
from meloreel.music.genres.classifier import CLAPGenreClassifier
from meloreel.music.genres.model_manager import GenreModelManager
from meloreel.music.genres.service import (
    GenreClassificationProgress,
    GenreClassificationResult,
    GenreClassificationService,
)


class GenreModelInstallSignals(QObject):
    finished = Signal(str)
    failed = Signal(str)


class GenreModelInstallWorker(QRunnable):
    def __init__(self, manager: GenreModelManager) -> None:
        super().__init__()
        self.manager = manager
        self.setAutoDelete(False)
        self.signals = GenreModelInstallSignals()

    def run(self) -> None:
        try:
            path = self.manager.install()
        except Exception as exc:
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.signals.finished.emit(str(path))


class GenreClassificationSignals(QObject):
    progress = Signal(object)
    finished = Signal(object)
    failed = Signal(str)


class GenreClassificationWorker(QRunnable):
    def __init__(
        self,
        database: Database,
        model_directory: Path,
        location_id: int | None,
    ) -> None:
        super().__init__()
        self.database = database
        self.model_directory = model_directory
        self.location_id = location_id
        self.setAutoDelete(False)
        self.signals = GenreClassificationSignals()

    def run(self) -> None:
        try:
            classifier = CLAPGenreClassifier(self.model_directory)
            service = GenreClassificationService(self.database, classifier)
            result: GenreClassificationResult = service.classify_missing(
                location_id=self.location_id,
                progress=self.signals.progress.emit,
            )
        except Exception as exc:
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.signals.finished.emit(result)
