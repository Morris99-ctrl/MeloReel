"""Review and export a read-only music library audit report."""

from __future__ import annotations

import csv
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from meloreel.music.library_audit import LibraryAuditReport


_CATEGORY_LABELS = {
    "duplicate_content": "Exact duplicate file",
    "unavailable_entry": "Unavailable library entry",
    "file_missing": "File missing from disk",
    "file_size_changed": "File size changed",
    "file_read_error": "Could not read file",
    "missing_title": "Missing title",
    "filename_title": "Title may be filename-derived",
    "missing_artist": "Missing artist",
    "missing_album": "Missing album",
    "missing_year": "Missing release year",
    "missing_genre": "Missing genre",
    "missing_duration": "Missing duration",
    "missing_codec": "Missing audio codec",
    "missing_artwork": "Missing artwork",
    "broken_artwork_reference": "Artwork file missing",
}


class LibraryAuditDialog(QDialog):
    """Display findings and export a report without changing indexed media."""

    def __init__(
        self,
        report: LibraryAuditReport,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.report = report
        self.setObjectName("libraryAuditDialog")
        self.setWindowTitle("Music Library Audit")
        self.resize(1120, 680)
        self._build_interface()

    def _build_interface(self) -> None:
        layout = QVBoxLayout(self)
        title = QLabel("Music Library Audit")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Read-only report. MeloReel has not changed, moved or deleted any media files."
        )
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        summary = QHBoxLayout()
        self.tracks_label = QLabel(f"Tracks inspected: {self.report.total_tracks:,}")
        self.available_label = QLabel(f"Indexed available: {self.report.available_tracks:,}")
        self.unavailable_label = QLabel(f"Unavailable: {self.report.unavailable_tracks:,}")
        self.duplicates_label = QLabel(
            f"Exact duplicate files: {self.report.duplicate_file_count:,}"
        )
        self.findings_label = QLabel(f"Findings: {self.report.issue_count:,}")
        for label in (
            self.tracks_label,
            self.available_label,
            self.unavailable_label,
            self.duplicates_label,
            self.findings_label,
        ):
            label.setObjectName("libraryAuditSummaryLabel")
            summary.addWidget(label)
        summary.addStretch(1)
        layout.addLayout(summary)

        hash_note = QLabel(
            f"Checked {self.report.files_checked:,} existing files and hashed "
            f"{self.report.files_hashed:,} same-size duplicate candidates using SHA-256."
        )
        hash_note.setObjectName("libraryAuditDetailLabel")
        layout.addWidget(hash_note)

        self.category_label = QLabel(self._category_summary())
        self.category_label.setObjectName("libraryAuditDetailLabel")
        self.category_label.setWordWrap(True)
        layout.addWidget(self.category_label)

        self.findings_table = QTableWidget(0, 5)
        self.findings_table.setObjectName("libraryAuditFindingsTable")
        self.findings_table.setHorizontalHeaderLabels(
            ["Track", "Artist", "Finding", "Details", "File"]
        )
        self.findings_table.setAlternatingRowColors(True)
        self.findings_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.findings_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.findings_table.setWordWrap(False)
        self.findings_table.setSortingEnabled(False)
        self.findings_table.horizontalHeader().setStretchLastSection(True)
        self.findings_table.setColumnWidth(0, 190)
        self.findings_table.setColumnWidth(1, 160)
        self.findings_table.setColumnWidth(2, 180)
        self.findings_table.setColumnWidth(3, 330)
        self._populate_findings()
        layout.addWidget(self.findings_table, 1)

        actions = QHBoxLayout()
        self.export_button = QPushButton("Export CSV Report")
        self.export_button.setObjectName("exportLibraryAuditButton")
        self.export_button.clicked.connect(self._export_report)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        actions.addWidget(self.export_button)
        actions.addStretch(1)
        actions.addWidget(close_button)
        layout.addLayout(actions)

    def _category_summary(self) -> str:
        if not self.report.issue_counts:
            return "No issues were found in the indexed music library."
        labels = [
            f"{_CATEGORY_LABELS.get(category, category)}: {count:,}"
            for category, count in sorted(self.report.issue_counts.items())
        ]
        return " · ".join(labels)

    def _populate_findings(self) -> None:
        self.findings_table.setRowCount(len(self.report.issues))
        for row, issue in enumerate(self.report.issues):
            values = (
                issue.title,
                issue.artist,
                _CATEGORY_LABELS.get(issue.category, issue.category),
                issue.detail,
                issue.path,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, issue.track_id)
                self.findings_table.setItem(row, column, item)

    def _export_report(self) -> None:
        destination, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export music library audit",
            str(Path.home() / "MeloReel-Library-Audit.csv"),
            "CSV report (*.csv)",
        )
        if not destination:
            return
        target = Path(destination)
        if target.suffix.casefold() != ".csv":
            target = target.with_suffix(".csv")
        try:
            with target.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(
                    ["Track ID", "Track", "Artist", "Finding", "Details", "Path"]
                )
                for issue in self.report.issues:
                    writer.writerow(
                        [
                            issue.track_id,
                            issue.title,
                            issue.artist,
                            _CATEGORY_LABELS.get(issue.category, issue.category),
                            issue.detail,
                            issue.path,
                        ]
                    )
                writer.writerow([])
                writer.writerow(["Duplicate groups"])
                writer.writerow(
                    ["SHA-256", "Size bytes", "Track ID", "Track", "Artist", "Path"]
                )
                for group in self.report.duplicate_groups:
                    for track in group.tracks:
                        writer.writerow(
                            [
                                group.sha256,
                                group.size_bytes,
                                track.id,
                                track.title,
                                track.artist,
                                track.path,
                            ]
                        )
        except OSError as exc:
            QMessageBox.warning(
                self, "Could not export audit report", f"{type(exc).__name__}: {exc}"
            )
            return
        QMessageBox.information(
            self,
            "Audit report exported",
            f"The read-only library audit report was exported to:\n{target}",
        )
