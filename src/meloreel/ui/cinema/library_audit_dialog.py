"""Review and export a read-only Cinema library audit report."""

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

from meloreel.cinema.library_audit import MovieLibraryAuditReport


_CATEGORY_LABELS = {
    "unavailable_entry": "Unavailable library entry",
    "file_missing": "Movie file missing from disk",
    "file_access_error": "Could not inspect movie file",
    "file_not_regular": "Movie path is not a file",
    "file_size_changed": "File size changed",
    "missing_title": "Missing title",
    "missing_year": "Missing release year",
    "missing_runtime": "Missing runtime",
    "missing_overview": "Missing description",
    "missing_genres": "Missing genres",
    "missing_poster": "Missing poster",
    "broken_poster_reference": "Poster file missing or invalid",
}


class MovieLibraryAuditDialog(QDialog):
    """Display findings and export a report without changing indexed media."""

    def __init__(
        self,
        report: MovieLibraryAuditReport,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.report = report
        self.setObjectName("movieLibraryAuditDialog")
        self.setWindowTitle("Cinema Library Audit")
        self.resize(1120, 680)
        self._build_interface()

    def _build_interface(self) -> None:
        layout = QVBoxLayout(self)
        title = QLabel("Cinema Library Audit")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Read-only report. MeloReel has not changed, moved or deleted any movie files."
        )
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        summary = QHBoxLayout()
        self.movies_label = QLabel(
            f"Movies inspected: {self.report.total_movies:,}"
        )
        self.available_label = QLabel(
            f"Indexed available: {self.report.available_movies:,}"
        )
        self.unavailable_label = QLabel(
            f"Unavailable: {self.report.unavailable_movies:,}"
        )
        self.files_label = QLabel(f"Files checked: {self.report.files_checked:,}")
        self.findings_label = QLabel(f"Findings: {self.report.issue_count:,}")
        for label in (
            self.movies_label,
            self.available_label,
            self.unavailable_label,
            self.files_label,
            self.findings_label,
        ):
            label.setObjectName("libraryAuditSummaryLabel")
            summary.addWidget(label)
        summary.addStretch(1)
        layout.addLayout(summary)

        self.category_label = QLabel(self._category_summary())
        self.category_label.setObjectName("libraryAuditDetailLabel")
        self.category_label.setWordWrap(True)
        layout.addWidget(self.category_label)

        self.findings_table = QTableWidget(0, 5)
        self.findings_table.setObjectName("movieLibraryAuditFindingsTable")
        self.findings_table.setHorizontalHeaderLabels(
            ["Movie", "Year", "Finding", "Details", "File"]
        )
        self.findings_table.setAlternatingRowColors(True)
        self.findings_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self.findings_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.findings_table.setWordWrap(False)
        self.findings_table.setSortingEnabled(False)
        self.findings_table.horizontalHeader().setStretchLastSection(True)
        self.findings_table.setColumnWidth(0, 190)
        self.findings_table.setColumnWidth(1, 70)
        self.findings_table.setColumnWidth(2, 205)
        self.findings_table.setColumnWidth(3, 330)
        self._populate_findings()
        layout.addWidget(self.findings_table, 1)

        actions = QHBoxLayout()
        self.export_button = QPushButton("Export CSV Report")
        self.export_button.setObjectName("exportMovieLibraryAuditButton")
        self.export_button.clicked.connect(self._export_report)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        actions.addWidget(self.export_button)
        actions.addStretch(1)
        actions.addWidget(close_button)
        layout.addLayout(actions)

    def _category_summary(self) -> str:
        if not self.report.issue_counts:
            return "No issues were found in the indexed Cinema library."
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
                str(issue.year) if issue.year is not None else "Unknown",
                _CATEGORY_LABELS.get(issue.category, issue.category),
                issue.detail,
                issue.path,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, issue.movie_id)
                self.findings_table.setItem(row, column, item)

    def _export_report(self) -> None:
        destination, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export Cinema library audit",
            str(Path.home() / "MeloReel-Cinema-Audit.csv"),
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
                    ["Movie ID", "Movie", "Year", "Finding", "Details", "Path"]
                )
                for issue in self.report.issues:
                    writer.writerow(
                        [
                            issue.movie_id,
                            issue.title,
                            issue.year if issue.year is not None else "",
                            _CATEGORY_LABELS.get(issue.category, issue.category),
                            issue.detail,
                            issue.path,
                        ]
                    )
        except OSError as exc:
            QMessageBox.warning(
                self,
                "Could not export Cinema audit report",
                f"{type(exc).__name__}: {exc}",
            )
            return
        QMessageBox.information(
            self,
            "Audit report exported",
            f"The read-only Cinema library audit report was exported to:\n{target}",
        )
