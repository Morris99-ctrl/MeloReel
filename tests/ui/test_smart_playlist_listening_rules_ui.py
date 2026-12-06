from __future__ import annotations

import pytest

from meloreel.ui.music.smart_playlist_dialog import _RuleEditorRow


@pytest.mark.ui
def test_smart_playlist_rule_editor_exposes_listening_fields(qtbot) -> None:
    row = _RuleEditorRow(lambda: None)
    qtbot.addWidget(row)

    play_count_index = row.field_combo.findData("play_count")
    assert play_count_index >= 0
    row.field_combo.setCurrentIndex(play_count_index)
    assert row.operator_combo.findData("greater_than") >= 0

    last_played_index = row.field_combo.findData("last_played")
    row.field_combo.setCurrentIndex(last_played_index)
    within_days_index = row.operator_combo.findData("within_days")
    assert within_days_index >= 0
    row.operator_combo.setCurrentIndex(within_days_index)
    assert row.value_edit.isEnabled()
    assert "days" in row.value_edit.placeholderText().casefold()
