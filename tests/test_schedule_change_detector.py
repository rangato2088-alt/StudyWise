
from datetime import datetime, timedelta

import pytest

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.algorithms.schedule_change_detector import (
    ScheduleChangeDetector
)


NOW = datetime(2026, 12, 1, 8, 0)

Detector = ScheduleChangeDetector


def study(task_id, start, end):

    return ScheduledBlock(
        "STUDY",
        NOW + timedelta(minutes=start),
        NOW + timedelta(minutes=end),
        task_id
    )


def rest(start, end):

    return ScheduledBlock(
        "BREAK",
        NOW + timedelta(minutes=start),
        NOW + timedelta(minutes=end)
    )


def counts(old, new, locks=()):

    return Detector.summarize(
        Detector.compare(
            old,
            new,
            locks
        )
    )


def test_empty_schedule():

    assert counts([], []) == {
        "KEEP": 0,
        "MOVE": 0,
        "REMOVE": 0,
        "ADD": 0
    }


def test_unchanged_session():

    block = study(1, 0, 25)

    result = counts(
        [block],
        [block]
    )

    assert result["KEEP"] == 1


def test_moved_session():

    result = counts(
        [study(1, 0, 25)],
        [study(1, 60, 85)]
    )

    assert result["MOVE"] == 1

    assert result["ADD"] == 0

    assert result["REMOVE"] == 0


def test_removed_session():

    result = counts(
        [study(1, 0, 25)],
        []
    )

    assert result["REMOVE"] == 1


def test_added_session():

    result = counts(
        [],
        [study(1, 0, 25)]
    )

    assert result["ADD"] == 1


def test_different_tasks_not_matched():

    result = counts(
        [study(1, 0, 25)],
        [study(2, 0, 25)]
    )

    assert result["REMOVE"] == 1

    assert result["ADD"] == 1

    assert result["MOVE"] == 0


def test_changed_duration():

    result = counts(
        [study(1, 0, 25)],
        [study(1, 0, 15)]
    )

    assert result["REMOVE"] == 1

    assert result["ADD"] == 1


def test_keep_exact_match_first():

    old = [
        study(1, 0, 25),
        study(1, 60, 85)
    ]

    new = [
        study(1, 60, 85),
        study(1, 90, 115)
    ]

    result = counts(old, new)

    assert result["KEEP"] == 1

    assert result["MOVE"] == 1


def test_no_duplicate_matching():

    result = counts(
        [
            study(1, 0, 25),
            study(1, 30, 55)
        ],
        [study(1, 60, 85)]
    )

    assert result["MOVE"] == 1

    assert result["REMOVE"] == 1


def test_nearest_moved_session():

    changes = Detector.compare(
        [study(1, 60, 85)],
        [
            study(1, 0, 25),
            study(1, 90, 115)
        ]
    )

    moved = next(
        item for item in changes
        if item.change_kind == "MOVE"
    )

    assert moved.new_block == (
        study(1, 90, 115)
    )


def test_locked_session_preserved():

    block = study(1, 0, 25)

    result = counts(
        [block],
        [block],
        [block]
    )

    assert result["KEEP"] == 1


def test_locked_session_cannot_move():

    block = study(1, 0, 25)

    with pytest.raises(
        ValueError,
        match="locked session"
    ):

        Detector.compare(
            [block],
            [study(1, 60, 85)],
            [block]
        )


def test_locked_session_cannot_be_removed():

    block = study(1, 0, 25)

    with pytest.raises(ValueError):

        Detector.compare(
            [block],
            [],
            [block]
        )


def test_unknown_locked_session():

    with pytest.raises(
        ValueError,
        match="original schedule"
    ):

        Detector.compare(
            [],
            [],
            [study(1, 0, 25)]
        )


def test_break_preserved():

    block = rest(25, 30)

    result = counts(
        [block],
        [block]
    )

    assert result["KEEP"] == 1


def test_changed_break():

    result = counts(
        [rest(25, 30)],
        [rest(55, 60)]
    )

    assert result["REMOVE"] == 1

    assert result["ADD"] == 1


def test_mixed_schedule_changes():

    old = [
        study(1, 0, 25),
        study(2, 30, 55),
        study(3, 60, 85)
    ]

    new = [
        study(4, 0, 25),
        study(2, 30, 55),
        study(3, 120, 145)
    ]

    assert counts(old, new) == {
        "KEEP": 1,
        "MOVE": 1,
        "REMOVE": 1,
        "ADD": 1
    }


def test_original_inputs_unchanged():

    old = [study(1, 0, 25)]

    new = [study(1, 60, 85)]

    old_copy = old.copy()

    new_copy = new.copy()

    Detector.compare(old, new)

    assert old == old_copy

    assert new == new_copy
