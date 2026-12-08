from __future__ import annotations

import csv
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from meloreel.cinema.library_audit import (
    MovieLibraryAuditIssue,
    MovieLibraryAuditReport,
)
from meloreel.database.connection import Database
from meloreel.ui.cinema.library_audit_dialog import MovieLibraryAuditDialog
from meloreel.ui.cinema.page import CinemaLibraryPage


@pytest.mark.ui
def test_cinema_audit_dialog_shows_findings_and_exports_csv(
    qtbot, tmp_path: Path, monkeypatch,
) -> None:
    report = MovieLibraryAuditReport(
        total_movies=3,
        available_movies=2,
        unavailable_movies=1,
        files_checked=2,
        issues=(
            MovieLibraryAuditIssue(
                11,
                "Broken Poster Film",
                2022,
                str(tmp_path / "movie.mkv"),
                "broken_poster_reference",
                "The assigned local poster file cannot be found or accessed.",
            ),
            MovieLibraryAuditIssue(
                13,
                "Unavailable Film",
                None,
                str(tmp_path / "gone.mp4"),
                "unavailable_entry",
                "The database currently marks this movie unavailable.",
            ),
        ),
    )
    dialog = MovieLibraryAuditDialog(report)
    qtbot.addWidget(dialog)

    assert dialog.findings_table.rowCount() == 2
    assert dialog.movies_label.text() == "Movies inspected: 3"
    assert dialog.unavailable_label.text() == "Unavailable: 1"
    assert dialog.files_label.text() == "Files checked: 2"
    assert "Poster file missing or invalid: 1" in dialog.category_label.text()
    assert "Unavailable library entry: 1" in dialog.category_label.text()
    assert dialog.findings_table.horizontalHeaderItem(2).text() == "Finding"

    destination = tmp_path / "reports" / "cinema-audit.csv"
    destination.parent.mkdir()
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *_args, **_kwargs: (str(destination), "CSV report (*.csv)"),
    )
    messages: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda _parent, _title, message: messages.append(message),
    )
    dialog.export_button.click()

    assert destination.is_file()
    with destination.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    assert rows[0] == ["Movie ID", "Movie", "Year", "Finding", "Details", "Path"]
    assert any(row and row[0] == "11" for row in rows)
    assert any(row and row[0] == "13" for row in rows)
    assert messages and str(destination) in messages[0]


@pytest.mark.ui
def test_cinema_page_starts_audit_worker_and_recovers_controls(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    class _Signal:
        def __init__(self) -> None:
            self.callback = None

        def connect(self, callback) -> None:
            self.callback = callback

        def emit(self, value) -> None:
            assert self.callback is not None
            self.callback(value)

    class _Signals:
        def __init__(self) -> None:
            self.progress = _Signal()
            self.finished = _Signal()
            self.failed = _Signal()

    class _Worker:
        def __init__(self, database) -> None:
            self.database = database
            self.signals = _Signals()

    class _Pool:
        def __init__(self) -> None:
            self.worker = None

        def start(self, worker) -> None:
            self.worker = worker

        def waitForDone(self) -> bool:
            return True

    database = Database.from_path(tmp_path / "meloreel.db")
    database.initialize()
    page = CinemaLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    pool = _Pool()
    page.thread_pool = pool
    monkeypatch.setattr(
        "meloreel.ui.cinema.page.MovieLibraryAuditWorker",
        _Worker,
    )
    warnings: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _parent, _title, message: warnings.append(message),
    )

    assert page.audit_button.isEnabled()
    page.audit_button.click()
    assert isinstance(pool.worker, _Worker)
    assert pool.worker.database is database
    assert not page.audit_button.isEnabled()
    assert not page.scan_button.isEnabled()
    assert not page.scan_progress.isHidden()

    pool.worker.signals.failed.emit("audit test failure")
    assert page.audit_button.isEnabled()
    assert page.scan_button.isEnabled() is (page.location_combo.currentData() is not None)
    assert page.scan_progress.isHidden()
    assert warnings == ["audit test failure"]
    page.shutdown()
    database.close()
