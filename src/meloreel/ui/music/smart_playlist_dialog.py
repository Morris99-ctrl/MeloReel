"""Dialog for creating, editing, previewing and playing smart playlists."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from meloreel.music.smart_playlists import (
    FIELD_OPERATORS,
    RULE_FIELDS,
    SmartPlaylistRule,
    SmartPlaylistService,
)


class _RuleEditorRow(QWidget):
    def __init__(self, remove_callback, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.field_combo = QComboBox()
        self.field_combo.setObjectName("smartRuleFieldCombo")
        for key, label in RULE_FIELDS:
            self.field_combo.addItem(label, key)
        self.operator_combo = QComboBox()
        self.operator_combo.setObjectName("smartRuleOperatorCombo")
        self.value_edit = QLineEdit()
        self.value_edit.setObjectName("smartRuleValueEdit")
        self.value_edit.setPlaceholderText("Enter a value")
        self.remove_button = QPushButton("Remove")
        self.remove_button.setObjectName("removeSmartRuleButton")
        self.remove_button.clicked.connect(remove_callback)
        layout.addWidget(self.field_combo, 2)
        layout.addWidget(self.operator_combo, 2)
        layout.addWidget(self.value_edit, 3)
        layout.addWidget(self.remove_button)
        self.field_combo.currentIndexChanged.connect(self._update_operators)
        self._update_operators()

    def _update_operators(self, *_args) -> None:
        field = self.field_combo.currentData()
        previous = self.operator_combo.currentData()
        self.operator_combo.blockSignals(True)
        self.operator_combo.clear()
        for key, label in FIELD_OPERATORS[field]:
            self.operator_combo.addItem(label, key)
        index = self.operator_combo.findData(previous)
        if index >= 0:
            self.operator_combo.setCurrentIndex(index)
        self.operator_combo.blockSignals(False)
        operator = self.operator_combo.currentData()
        self.value_edit.setEnabled(operator != "is_set")
        self.value_edit.setPlaceholderText(
            "Number of days, e.g. 30"
            if field == "last_played" and operator in {"within_days", "older_than_days"}
            else "true or false"
            if field == "lossless"
            else "minimum, maximum"
            if operator == "between"
            else "Not required"
            if operator == "is_set"
            else "Enter a value"
        )

    def set_rule(self, rule: SmartPlaylistRule) -> None:
        field_index = self.field_combo.findData(rule.field)
        self.field_combo.setCurrentIndex(max(field_index, 0))
        operator_index = self.operator_combo.findData(rule.operator)
        self.operator_combo.setCurrentIndex(max(operator_index, 0))
        if isinstance(rule.value, tuple):
            text = f"{rule.value[0]}, {rule.value[1]}"
        elif rule.value is None:
            text = ""
        elif isinstance(rule.value, bool):
            text = "true" if rule.value else "false"
        else:
            text = str(rule.value)
        self.value_edit.setText(text)
        self._update_operators()

    def to_rule(self) -> SmartPlaylistRule:
        field = str(self.field_combo.currentData())
        operator = str(self.operator_combo.currentData())
        raw = self.value_edit.text().strip()
        if operator == "is_set":
            value = None
        elif field == "lossless":
            lowered = raw.casefold()
            if lowered not in {"true", "false"}:
                raise ValueError("Choose true or false for the Lossless rule.")
            value = lowered == "true"
        else:
            value = raw
        return SmartPlaylistRule(field, operator, value)


class SmartPlaylistDialog(QDialog):
    """Manage saved rule sets; previews always query the current library metadata."""

    def __init__(self, service: SmartPlaylistService, playback_controller, parent=None) -> None:
        super().__init__(parent)
        self.service = service
        self.playback_controller = playback_controller
        self._selected_id: int | None = None
        self._preview_tracks = []
        self.rule_rows: list[_RuleEditorRow] = []
        self.setObjectName("smartPlaylistDialog")
        self.setWindowTitle("Smart Playlists")
        self.resize(900, 650)
        self._build_interface()
        self._refresh_saved_playlists()

    def _build_interface(self) -> None:
        layout = QVBoxLayout(self)
        title = QLabel("Smart Playlists")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Build playlists from track metadata. Matches are calculated from your current library."
        )
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        saved_row = QHBoxLayout()
        saved_row.addWidget(QLabel("Saved smart playlists"))
        self.saved_combo = QComboBox()
        self.saved_combo.setObjectName("savedSmartPlaylistCombo")
        self.saved_combo.currentIndexChanged.connect(self._on_saved_selection_changed)
        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("deleteSmartPlaylistButton")
        self.delete_button.clicked.connect(self._delete_selected)
        saved_row.addWidget(self.saved_combo, 1)
        saved_row.addWidget(self.delete_button)
        layout.addLayout(saved_row)

        self.name_edit = QLineEdit()
        self.name_edit.setObjectName("smartPlaylistNameEdit")
        self.name_edit.setPlaceholderText("Smart playlist name")
        self.description_edit = QLineEdit()
        self.description_edit.setObjectName("smartPlaylistDescriptionEdit")
        self.description_edit.setPlaceholderText("Description (optional)")
        layout.addWidget(self.name_edit)
        layout.addWidget(self.description_edit)

        logic_row = QHBoxLayout()
        logic_row.addWidget(QLabel("Match"))
        self.match_combo = QComboBox()
        self.match_combo.setObjectName("smartPlaylistMatchCombo")
        self.match_combo.addItem("All rules (AND)", "all")
        self.match_combo.addItem("Any rule (OR)", "any")
        self.match_combo.addItem("At least N rules", "minimum")
        self.minimum_matches_spin = QSpinBox()
        self.minimum_matches_spin.setObjectName("smartPlaylistMinimumMatchesSpin")
        self.minimum_matches_spin.setRange(1, 10)
        self.minimum_matches_spin.setValue(2)
        logic_row.addWidget(self.match_combo)
        logic_row.addWidget(self.minimum_matches_spin)
        logic_row.addStretch(1)
        layout.addLayout(logic_row)
        self.match_combo.currentIndexChanged.connect(self._update_match_controls)

        result_row = QHBoxLayout()
        result_row.addWidget(QLabel("Sort results"))
        self.sort_combo = QComboBox()
        self.sort_combo.setObjectName("smartPlaylistSortCombo")
        for value, label in (
            ("title", "Track title"),
            ("artist", "Artist"),
            ("album", "Album"),
            ("year", "Release year"),
            ("duration", "Duration"),
            ("play_count", "Qualified plays"),
            ("listened_time", "Listening time"),
            ("last_played", "Last played"),
            ("random", "Random"),
        ):
            self.sort_combo.addItem(label, value)
        self.sort_direction_combo = QComboBox()
        self.sort_direction_combo.setObjectName("smartPlaylistSortDirectionCombo")
        self.sort_direction_combo.addItem("Ascending", False)
        self.sort_direction_combo.addItem("Descending", True)
        self.limit_results_checkbox = QCheckBox("Limit matching tracks")
        self.limit_results_checkbox.setObjectName("smartPlaylistLimitResultsCheck")
        self.result_limit_spin = QSpinBox()
        self.result_limit_spin.setObjectName("smartPlaylistResultLimitSpin")
        self.result_limit_spin.setRange(1, 5000)
        self.result_limit_spin.setValue(100)
        result_row.addWidget(self.sort_combo, 2)
        result_row.addWidget(self.sort_direction_combo)
        result_row.addWidget(self.limit_results_checkbox)
        result_row.addWidget(self.result_limit_spin)
        result_row.addStretch(1)
        layout.addLayout(result_row)
        self.sort_combo.currentIndexChanged.connect(self._update_match_controls)
        self.limit_results_checkbox.toggled.connect(self._update_match_controls)

        self.rules_layout = QVBoxLayout()
        self.rules_layout.setSpacing(7)
        layout.addLayout(self.rules_layout)
        rule_actions = QHBoxLayout()
        self.add_rule_button = QPushButton("Add Rule")
        self.add_rule_button.setObjectName("addSmartRuleButton")
        self.add_rule_button.clicked.connect(self._add_rule_row)
        self.remove_rule_button = QPushButton("Remove Last Rule")
        self.remove_rule_button.setObjectName("removeLastSmartRuleButton")
        self.remove_rule_button.clicked.connect(self._remove_last_rule)
        rule_actions.addWidget(self.add_rule_button)
        rule_actions.addWidget(self.remove_rule_button)
        rule_actions.addStretch(1)
        layout.addLayout(rule_actions)
        self._add_rule_row()

        preview_actions = QHBoxLayout()
        self.preview_button = QPushButton("Preview Matches")
        self.preview_button.setObjectName("previewSmartPlaylistButton")
        self.preview_button.clicked.connect(self._preview)
        self.save_button = QPushButton("Save Smart Playlist")
        self.save_button.setObjectName("saveSmartPlaylistButton")
        self.save_button.clicked.connect(self._save)
        self.play_button = QPushButton("Play Matches")
        self.play_button.setObjectName("playSmartPlaylistMatchesButton")
        self.play_button.setEnabled(False)
        self.play_button.clicked.connect(self._play_matches)
        preview_actions.addWidget(self.preview_button)
        preview_actions.addWidget(self.save_button)
        preview_actions.addWidget(self.play_button)
        preview_actions.addStretch(1)
        layout.addLayout(preview_actions)

        self.preview_count_label = QLabel("Preview a rule set to see matching tracks.")
        self.preview_count_label.setObjectName("smartPlaylistPreviewCountLabel")
        layout.addWidget(self.preview_count_label)
        self.preview_table = QTableWidget(0, 5)
        self.preview_table.setObjectName("smartPlaylistPreviewTable")
        self.preview_table.setHorizontalHeaderLabels(
            ["Track", "Artist", "Album", "Genre", "Duration"]
        )
        self.preview_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.preview_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.preview_table.setAlternatingRowColors(True)
        self.preview_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.preview_table, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("smartPlaylistStatusLabel")
        layout.addWidget(self.status_label)
        close_row = QHBoxLayout()
        close_row.addStretch(1)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.accept)
        close_row.addWidget(self.close_button)
        layout.addLayout(close_row)

    def _refresh_saved_playlists(self, preferred_id: int | None = None) -> None:
        self.saved_combo.blockSignals(True)
        self.saved_combo.clear()
        self.saved_combo.addItem("New smart playlist", None)
        summaries = self.service.list_smart_playlists()
        for summary in summaries:
            self.saved_combo.addItem(summary.name, summary.id)
        index = self.saved_combo.findData(preferred_id)
        self.saved_combo.setCurrentIndex(max(index, 0))
        self.saved_combo.blockSignals(False)
        self._on_saved_selection_changed(self.saved_combo.currentIndex())

    def _on_saved_selection_changed(self, _index: int) -> None:
        playlist_id = self.saved_combo.currentData()
        self._selected_id = int(playlist_id) if playlist_id is not None else None
        self.delete_button.setEnabled(self._selected_id is not None)
        if self._selected_id is None:
            self.name_edit.clear()
            self.description_edit.clear()
            self.match_combo.setCurrentIndex(self.match_combo.findData("all"))
            self.minimum_matches_spin.setValue(2)
            self.sort_combo.setCurrentIndex(self.sort_combo.findData("title"))
            self.sort_direction_combo.setCurrentIndex(0)
            self.limit_results_checkbox.setChecked(False)
            self.result_limit_spin.setValue(100)
            self._clear_rules()
            self._add_rule_row()
            self._clear_preview()
            self._update_match_controls()
            return
        summary = self.service.get_smart_playlist(self._selected_id)
        if summary is None:
            self._refresh_saved_playlists()
            return
        self.name_edit.setText(summary.name)
        self.description_edit.setText(summary.description or "")
        match_value = (
            "minimum"
            if summary.minimum_matches is not None
            else "all"
            if summary.match_all
            else "any"
        )
        self.match_combo.setCurrentIndex(self.match_combo.findData(match_value))
        self._clear_rules()
        for rule in summary.rules:
            self._add_rule_row(rule)
        self.minimum_matches_spin.setValue(summary.minimum_matches or 2)
        self.sort_combo.setCurrentIndex(self.sort_combo.findData(summary.sort_by))
        self.sort_direction_combo.setCurrentIndex(
            self.sort_direction_combo.findData(summary.sort_descending)
        )
        self.limit_results_checkbox.setChecked(summary.result_limit is not None)
        if summary.result_limit is not None:
            self.result_limit_spin.setValue(summary.result_limit)
        self._update_match_controls()
        self._preview()

    def _add_rule_row(self, rule: SmartPlaylistRule | None = None) -> None:
        if len(self.rule_rows) >= 10:
            return
        row = _RuleEditorRow(self._remove_rule_row)
        self.rule_rows.append(row)
        self.rules_layout.addWidget(row)
        if rule is not None:
            row.set_rule(rule)
        self.remove_rule_button.setEnabled(len(self.rule_rows) > 1)
        self.add_rule_button.setEnabled(len(self.rule_rows) < 10)
        self._update_match_controls()

    def _remove_rule_row(self) -> None:
        sender = self.sender()
        target = next(
            (item for item in self.rule_rows if item.remove_button is sender),
            self.rule_rows[-1],
        )
        if len(self.rule_rows) <= 1:
            return
        self.rule_rows.remove(target)
        self.rules_layout.removeWidget(target)
        target.deleteLater()
        self.remove_rule_button.setEnabled(len(self.rule_rows) > 1)
        self.add_rule_button.setEnabled(len(self.rule_rows) < 10)
        self._update_match_controls()

    def _remove_last_rule(self) -> None:
        if len(self.rule_rows) > 1:
            row = self.rule_rows.pop()
            self.rules_layout.removeWidget(row)
            row.deleteLater()
            self.remove_rule_button.setEnabled(len(self.rule_rows) > 1)
            self.add_rule_button.setEnabled(len(self.rule_rows) < 10)
            self._update_match_controls()

    def _clear_rules(self) -> None:
        for row in self.rule_rows:
            self.rules_layout.removeWidget(row)
            row.deleteLater()
        self.rule_rows.clear()

    def _build_rules(self) -> tuple[SmartPlaylistRule, ...]:
        return tuple(row.to_rule() for row in self.rule_rows)

    def _current_match_settings(self) -> dict[str, object]:
        mode = self.match_combo.currentData()
        return {
            "match_all": mode == "all",
            "minimum_matches": (
                self.minimum_matches_spin.value()
                if mode == "minimum"
                else None
            ),
        }

    def _current_result_settings(self) -> dict[str, object]:
        return {
            "sort_by": str(self.sort_combo.currentData()),
            "sort_descending": bool(self.sort_direction_combo.currentData()),
            "result_limit": (
                self.result_limit_spin.value()
                if self.limit_results_checkbox.isChecked()
                else None
            ),
        }

    def _update_match_controls(self, *_args) -> None:
        rule_count = max(1, len(self.rule_rows))
        self.minimum_matches_spin.setMaximum(rule_count)
        self.minimum_matches_spin.setEnabled(
            self.match_combo.currentData() == "minimum"
        )
        self.sort_direction_combo.setEnabled(
            self.sort_combo.currentData() != "random"
        )
        self.result_limit_spin.setEnabled(self.limit_results_checkbox.isChecked())

    def _clear_preview(self) -> None:
        self._preview_tracks = []
        self.preview_table.setRowCount(0)
        self.preview_count_label.setText("Preview a rule set to see matching tracks.")
        self.play_button.setEnabled(False)

    def _preview(self) -> None:
        try:
            preview = self.service.preview_rules(
                self._build_rules(),
                **self._current_match_settings(),
                **self._current_result_settings(),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid smart playlist", str(exc))
            return
        self._preview_tracks = list(preview.tracks)
        self.preview_table.setRowCount(len(preview.tracks))
        for index, track in enumerate(preview.tracks):
            title_item = QTableWidgetItem(track.title)
            title_item.setData(Qt.ItemDataRole.UserRole, track.id)
            title_item.setToolTip(track.path)
            values = (
                title_item,
                QTableWidgetItem(track.artist),
                QTableWidgetItem(track.album),
                QTableWidgetItem(track.genres or "Unclassified"),
                QTableWidgetItem(
                    f"{track.duration_seconds:.0f}s"
                    if track.duration_seconds is not None
                    else "—"
                ),
            )
            for column, item in enumerate(values):
                self.preview_table.setItem(index, column, item)
        suffix = (
            f" (showing the first {len(preview.tracks):,})"
            if preview.truncated
            else ""
        )
        self.preview_count_label.setText(
            f"{preview.total_count:,} matching track(s){suffix}"
        )
        self.play_button.setEnabled(bool(preview.tracks))
        self.status_label.setText("Preview refreshed from the current library.")

    def _save(self) -> None:
        try:
            rules = self._build_rules()
            match_settings = self._current_match_settings()
            result_settings = self._current_result_settings()
            if self._selected_id is None:
                playlist_id = self.service.create_smart_playlist(
                    self.name_edit.text(),
                    rules,
                    **match_settings,
                    **result_settings,
                    description=self.description_edit.text(),
                )
                message = "Smart playlist created."
            else:
                updated = self.service.update_smart_playlist(
                    self._selected_id,
                    self.name_edit.text(),
                    rules,
                    **match_settings,
                    **result_settings,
                    description=self.description_edit.text(),
                )
                if not updated:
                    raise ValueError("The selected smart playlist no longer exists.")
                playlist_id = self._selected_id
                message = "Smart playlist updated."
        except ValueError as exc:
            QMessageBox.warning(self, "Could not save smart playlist", str(exc))
            return
        self._refresh_saved_playlists(playlist_id)
        self.status_label.setText(message)

    def _delete_selected(self) -> None:
        if self._selected_id is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete smart playlist",
            "Delete this saved smart playlist definition?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.service.delete_smart_playlist(self._selected_id)
        self._refresh_saved_playlists()
        self.status_label.setText("Smart playlist deleted.")

    def _play_matches(self) -> None:
        try:
            current_matches = self.service.preview_rules(
                self._build_rules(),
                **self._current_match_settings(),
                **self._current_result_settings(),
                limit=None,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid smart playlist", str(exc))
            return
        if not current_matches.tracks:
            self._clear_preview()
            return
        tracks = list(current_matches.tracks)
        self.playback_controller.play_queue(
            tracks,
            preserve_order=True,
        )
        self.status_label.setText(
            f"Playing all {len(tracks):,} matching track(s)."
        )
