from __future__ import annotations

import csv
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from meloreel.database.connection import Database
from meloreel.music.library_audit import (
    DuplicateFileGroup,
    LibraryAuditIssue,
    LibraryAuditReport,
    LibraryAuditTrack,
)
from meloreel.ui.music.library_audit_dialog import LibraryAuditDialog
from meloreel.ui.music.library_page import MusicLibraryPage


@pytest.mark.ui
def test_library_audit_dialog_displays_and_exports_findings(
    qtbot,
    tmp_path: Path,
    monkeypatch,
) -> None:
    track_a = LibraryAuditTrack(
        id=11,
        title="Duplicate One",
        artist="Test Artist",
        album="Test Album",
        path=str(tmp_path / "one.mp3"),
        size_bytes=120,
    )
    track_b = LibraryAuditTrack(
        id=12,
        title="Duplicate Two",
        artist="Test Artist",
        album="Test Album",
        path=str(tmp_path / "two.mp3"),
        size_bytes=120,
    )
    report = LibraryAuditReport(
        total_tracks=3,
        available_tracks=2,
        unavailable_tracks=1,
        files_checked=2,
        files_hashed=2,
        duplicate_groups=(
            DuplicateFileGroup(
                sha256="a" * 64,
                size_bytes=120,
                tracks=(track_a, track_b),
            ),
        ),
        issues=(
            LibraryAuditIssue(
                11,
                "Duplicate One",
                "Test Artist",
                track_a.path,
                "duplicate_content",
                "Exact content match shared by 2 files.",
            ),
            LibraryAuditIssue(
                13,
                "Unavailable Track",
                "Test Artist",
                str(tmp_path / "gone.mp3"),
                "unavailable_entry",
                "The database currently marks this track unavailable.",
            ),
        ),
    )
    dialog = LibraryAuditDialog(report)
    qtbot.addWidget(dialog)

    assert dialog.findings_table.rowCount() == 2
    assert dialog.tracks_label.text() == "Tracks inspected: 3"
    assert dialog.unavailable_label.text() == "Unavailable: 1"
    assert dialog.duplicates_label.text() == "Exact duplicate files: 2"
    assert "Exact duplicate file: 1" in dialog.category_label.text()
    assert "Unavailable library entry: 1" in dialog.category_label.text()
    assert dialog.findings_table.horizontalHeaderItem(2).text() == "Finding"

    destination = tmp_path / "reports" / "audit.csv"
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
    assert rows[0] == ["Track ID", "Track", "Artist", "Finding", "Details", "Path"]
    assert any(row and row[0] == "11" for row in rows)
    assert ["Duplicate groups"] in rows
    assert any(row and row[0] == "a" * 64 for row in rows)
    assert messages and str(destination) in messages[0]


@pytest.mark.ui
def test_music_library_page_starts_audit_worker_and_recovers_controls(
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
    page = MusicLibraryPage(database, tmp_path / "artwork")
    qtbot.addWidget(page)
    pool = _Pool()
    page.thread_pool = pool
    monkeypatch.setattr(
        "meloreel.ui.music.library_page.LibraryAuditWorker",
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
    assert page.scan_button.isEnabled() is (page.location_combo.count() > 0)
    assert page.scan_progress.isHidden()
    assert warnings == ["audit test failure"]
    page.shutdown()
    database.close()
