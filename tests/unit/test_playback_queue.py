from __future__ import annotations

import random

import pytest

from meloreel.music.queue import PlaybackQueue, RepeatMode


def test_queue_plays_in_order_and_stops_at_end() -> None:
    queue = PlaybackQueue[str]()
    assert queue.set_tracks(["A", "B", "C"], start_index=1) == "B"
    assert queue.next_track() == "C"
    assert queue.next_track() is None


def test_repeat_one_repeats_only_on_natural_end() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B"])
    queue.set_repeat_mode(RepeatMode.ONE)

    assert queue.next_track(natural_end=True) == "A"
    assert queue.next_track() == "B"


def test_repeat_all_wraps_to_the_start() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B"])
    queue.set_repeat_mode(RepeatMode.ALL)

    assert queue.next_track() == "B"
    assert queue.next_track() == "A"
    assert queue.previous_track() == "B"


def test_shuffle_keeps_current_track_and_visits_each_track_once() -> None:
    queue = PlaybackQueue[str](random_source=random.Random(17))
    queue.set_tracks(["A", "B", "C", "D"], start_index=0)
    assert queue.current_track == "A"

    queue.set_shuffle(True)
    assert queue.current_track == "A"
    sequence = [queue.current_track]
    while True:
        track = queue.next_track()
        if track is None:
            break
        sequence.append(track)

    assert len(sequence) == 4
    assert set(sequence) == {"A", "B", "C", "D"}


def test_disabling_shuffle_preserves_current_track_and_restores_natural_order() -> None:
    queue = PlaybackQueue[str](random_source=random.Random(4))
    queue.set_tracks(["A", "B", "C", "D"], start_index=1)
    queue.set_shuffle(True)
    queue.next_track()
    current = queue.current_track

    queue.set_shuffle(False)
    assert queue.current_track == current
    current_index = queue.current_index
    expected = ["A", "B", "C", "D"][current_index + 1] if current_index < 3 else None
    assert queue.next_track() == expected


def test_invalid_start_index_is_rejected() -> None:
    queue = PlaybackQueue[str]()
    with pytest.raises(IndexError):
        queue.set_tracks(["A"], start_index=1)



def test_queue_can_preserve_album_order_without_changing_shuffle_preference() -> None:
    queue = PlaybackQueue[str](random_source=random.Random(23))
    queue.set_shuffle(True)
    assert queue.shuffle_enabled is True

    queue.set_tracks(
        ["Disc 1 Track 1", "Disc 1 Track 2", "Disc 2 Track 1"],
        shuffle=False,
    )

    assert queue.shuffle_enabled is True
    assert queue.ordered_tracks == (
        "Disc 1 Track 1",
        "Disc 1 Track 2",
        "Disc 2 Track 1",
    )
    assert queue.next_track() == "Disc 1 Track 2"
    assert queue.next_track() == "Disc 2 Track 1"

    queue.set_repeat_mode(RepeatMode.ALL)
    assert queue.next_track() == "Disc 1 Track 1"
    assert queue.ordered_tracks == (
        "Disc 1 Track 1",
        "Disc 1 Track 2",
        "Disc 2 Track 1",
    )

    # The override applies only to the active queue. A later queue follows
    # the still-enabled global shuffle preference.
    queue.set_tracks(["A", "B", "C", "D"])
    assert queue.shuffle_enabled is True
    assert queue.current_track == "A"
    assert queue.ordered_tracks == ("A", "D", "B", "C")


def test_queue_reordering_preserves_current_track_and_shuffle_order() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B", "C", "D"], start_index=1)

    assert queue.move(3, 0) == "B"
    assert queue.ordered_tracks == ("D", "A", "B", "C")
    assert queue.current_track == "B"
    assert queue.current_order_position == 2
    assert queue.previous_track() == "A"


def test_queue_remove_before_current_preserves_current_track() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B", "C"], start_index=2)

    assert queue.remove(0) == "C"
    assert queue.ordered_tracks == ("B", "C")
    assert queue.current_track == "C"
    assert queue.current_order_position == 1
    assert queue.next_track() is None


def test_queue_remove_current_selects_next_then_previous_at_end() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B", "C"], start_index=1)

    assert queue.remove(1) == "C"
    assert queue.ordered_tracks == ("A", "C")
    assert queue.current_track == "C"
    assert queue.current_order_position == 1

    assert queue.remove(1) == "A"
    assert queue.current_track == "A"
    assert queue.current_order_position == 0

    assert queue.remove(0) is None
    assert queue.tracks == ()
    assert queue.ordered_tracks == ()
    assert queue.current_order_position == -1


def test_queue_reordering_and_removal_validate_positions() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B"])

    with pytest.raises(IndexError, match="order_position"):
        queue.move(-1, 0)
    with pytest.raises(IndexError, match="target_position"):
        queue.move(0, 2)
    with pytest.raises(IndexError, match="order_position"):
        queue.remove(2)


def test_queue_reorder_and_removal_keep_shuffled_current_track() -> None:
    queue = PlaybackQueue[str](random_source=random.Random(17))
    queue.set_tracks(["A", "B", "C", "D"], start_index=0)
    queue.set_shuffle(True)
    original_current = queue.current_track

    assert queue.move(3, 1) == original_current
    assert queue.current_track == original_current
    assert queue.current_order_position == queue.ordered_tracks.index(original_current)

    current_position = queue.current_order_position
    assert queue.remove(current_position) == queue.current_track
    assert len(queue.tracks) == 3
    assert len(queue.ordered_tracks) == 3



def test_append_preserves_current_track_and_adds_entries_to_queue_end() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B"], start_index=0)

    assert queue.append(["C", "D"]) == "A"
    assert queue.ordered_tracks == ("A", "B", "C", "D")
    assert queue.current_track == "A"
    assert queue.next_track() == "B"
    assert queue.next_track() == "C"


def test_insert_next_places_entries_after_current_without_reordering_existing_items() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B", "C"], start_index=1)

    assert queue.insert_next(["X", "Y"]) == "B"
    assert queue.ordered_tracks == ("A", "B", "X", "Y", "C")
    assert queue.current_track == "B"
    assert queue.next_track() == "X"
    assert queue.next_track() == "Y"
    assert queue.next_track() == "C"


def test_queue_insertion_preserves_shuffled_order_and_current_position() -> None:
    queue = PlaybackQueue[str](random_source=random.Random(17))
    queue.set_tracks(["A", "B", "C", "D"], start_index=0)
    queue.set_shuffle(True)
    queue.next_track()
    before = queue.ordered_tracks
    current = queue.current_track
    current_position = queue.current_order_position

    queue.insert_next(["X", "Y"])

    expected = before[:current_position + 1] + ("X", "Y") + before[current_position + 1:]
    assert queue.ordered_tracks == expected
    assert queue.current_track == current
    assert queue.current_order_position == current_position
    assert queue.next_track() == "X"


def test_queue_append_and_insert_allow_duplicate_track_entries() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B"], start_index=0)

    queue.insert_next(["B", "B"])
    queue.append(["A"])

    assert queue.ordered_tracks == ("A", "B", "B", "B", "A")
    assert queue.current_track == "A"


def test_empty_queue_append_and_insert_select_first_new_item() -> None:
    queue = PlaybackQueue[str]()
    assert queue.append(["A", "B"]) == "A"
    assert queue.ordered_tracks == ("A", "B")

    queue.clear()
    assert queue.insert_next(["X", "Y"]) == "X"
    assert queue.ordered_tracks == ("X", "Y")


def test_empty_additions_are_no_op_for_a_populated_queue() -> None:
    queue = PlaybackQueue[str]()
    queue.set_tracks(["A", "B"], start_index=1)
    before = (queue.tracks, queue.ordered_tracks, queue.current_order_position)

    assert queue.append([]) == "B"
    assert queue.insert_next([]) == "B"
    assert (queue.tracks, queue.ordered_tracks, queue.current_order_position) == before
