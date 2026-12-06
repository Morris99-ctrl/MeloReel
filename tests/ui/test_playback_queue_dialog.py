from __future__ import annotations

from dataclasses import dataclass

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QDialog

from meloreel.music.queue import PlaybackQueue
from meloreel.ui.music.player_bar import PlaybackQueueDialog


@dataclass(frozen=True)
class _Track:
    title: str
    artist: str


class _QueueController(QObject):
    queue_changed = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.queue: PlaybackQueue[_Track] = PlaybackQueue()
        self.queue.set_tracks(
            [
                _Track("First", "Artist A"),
                _Track("Second", "Artist B"),
                _Track("Third", "Artist C"),
            ],
            start_index=1,
        )
        self.played: tuple[tuple[_Track, ...], int, bool] | None = None

    def _emit_queue_changed(self) -> None:
        self.queue_changed.emit(
            self.queue.ordered_tracks,
            self.queue.current_order_position,
        )

    def move_queue_item(self, order_position: int, target_position: int) -> None:
        self.queue.move(order_position, target_position)
        self._emit_queue_changed()

    def remove_queue_item(self, order_position: int) -> None:
        self.queue.remove(order_position)
        self._emit_queue_changed()

    def clear_queue(self) -> None:
        self.queue.clear()
        self._emit_queue_changed()

    def play_queue(
        self,
        tracks: list[_Track],
        start_index: int = 0,
        *,
        preserve_order: bool = False,
    ) -> None:
        self.played = (tuple(tracks), start_index, preserve_order)
        self.queue.set_tracks(
            tracks,
            start_index,
            shuffle=False if preserve_order else None,
        )
        self._emit_queue_changed()


@pytest.mark.ui
def test_playback_queue_dialog_moves_removes_and_clears_items(
    qtbot,
) -> None:
    controller = _QueueController()
    dialog = PlaybackQueueDialog(controller)
    qtbot.addWidget(dialog)

    assert dialog.queue_list.count() == 3
    assert dialog.queue_list.currentRow() == 1
    assert dialog.queue_list.item(1).text().startswith("▶")
    assert dialog.move_up_button.isEnabled()
    assert dialog.move_down_button.isEnabled()
    assert dialog.remove_button.isEnabled()
    assert dialog.clear_button.isEnabled()

    dialog.queue_list.setCurrentRow(2)
    dialog.move_up_button.click()
    assert [track.title for track in controller.queue.ordered_tracks] == [
        "First",
        "Third",
        "Second",
    ]
    assert controller.queue.current_track.title == "Second"
    assert controller.queue.current_order_position == 2

    dialog.queue_list.setCurrentRow(2)
    dialog.remove_button.click()
    assert [track.title for track in controller.queue.ordered_tracks] == [
        "First",
        "Third",
    ]
    assert controller.queue.current_track.title == "Third"
    assert controller.queue.current_order_position == 1

    dialog.queue_list.setCurrentRow(0)
    dialog.remove_button.click()
    assert [track.title for track in controller.queue.ordered_tracks] == ["Third"]
    assert controller.queue.current_track.title == "Third"
    assert controller.queue.current_order_position == 0

    dialog.remove_button.click()
    assert dialog.queue_list.count() == 0
    assert not dialog.play_selected_button.isEnabled()
    assert not dialog.clear_button.isEnabled()
    assert not dialog.remove_button.isEnabled()


@pytest.mark.ui
def test_playback_queue_dialog_plays_selected_track_in_visible_order(
    qtbot,
) -> None:
    controller = _QueueController()
    dialog = PlaybackQueueDialog(controller)
    qtbot.addWidget(dialog)

    dialog.queue_list.setCurrentRow(2)
    dialog.play_selected_button.click()

    assert controller.played is not None
    tracks, start_index, preserve_order = controller.played
    assert [track.title for track in tracks] == ["First", "Second", "Third"]
    assert start_index == 2
    assert preserve_order is True
    assert dialog.result() == QDialog.DialogCode.Accepted


@pytest.mark.ui
def test_queue_context_menu_moves_selected_entry_to_play_next_and_removes_items(
    qtbot,
) -> None:
    controller = _QueueController()
    dialog = PlaybackQueueDialog(controller)
    qtbot.addWidget(dialog)

    menu = dialog._build_queue_context_menu(0)
    actions = {action.text(): action for action in menu.actions() if action.text()}
    assert set(actions) == {"Play Now", "Play Next", "Remove from Queue"}
    assert actions["Play Next"].isEnabled()

    actions["Play Next"].trigger()
    assert [track.title for track in controller.queue.ordered_tracks] == [
        "Second",
        "First",
        "Third",
    ]
    assert controller.queue.current_track.title == "Second"
    assert controller.queue.current_order_position == 0
    assert dialog.queue_list.currentRow() == 1

    remove_menu = dialog._build_queue_context_menu(2)
    remove_actions = {
        action.text(): action for action in remove_menu.actions() if action.text()
    }
    remove_actions["Remove from Queue"].trigger()
    assert [track.title for track in controller.queue.ordered_tracks] == [
        "Second",
        "First",
    ]


@pytest.mark.ui
def test_queue_context_menu_play_now_starts_from_selected_row(qtbot) -> None:
    controller = _QueueController()
    dialog = PlaybackQueueDialog(controller)
    qtbot.addWidget(dialog)

    menu = dialog._build_queue_context_menu(2)
    actions = {action.text(): action for action in menu.actions() if action.text()}
    actions["Play Now"].trigger()

    assert controller.played is not None
    tracks, start_index, preserve_order = controller.played
    assert [track.title for track in tracks] == ["First", "Second", "Third"]
    assert start_index == 2
    assert preserve_order is True
