
from datetime import timedelta

import pytest

from test_advanced_scheduling_engine import NOW

from test_continuous_scheduling_engine import (
    make_corrected_engine
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.algorithms.continuous_locked_scheduling_engine import (
    ContinuousLockedSchedulingEngine
)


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


def make_engine(
    tasks,
    locks=(),
    windows=None,
    dependencies=(),
    allocation=100
):

    base = make_corrected_engine(
        tasks,
        windows=windows,
        dependencies=dependencies,
        allocation=allocation
    )

    return ContinuousLockedSchedulingEngine(
        base.foundation,
        base.provider,
        locks
    )


def test_without_locks():

    engine = make_engine([
        {"id": 1, "minutes": 120, "split": False}
    ])

    result = engine.generate()

    assert result.total_focus_minutes == 120

    assert result.total_break_minutes == 20


def test_locked_session_preserved():

    lock = study(1, 60, 85)

    engine = make_engine(
        [
            {"id": 1, "minutes": 25},
            {"id": 2, "minutes": 50}
        ],
        [lock]
    )

    assert lock in engine.generate().blocks


def test_old_long_locked_session_rejected():

    with pytest.raises(
        ValueError,
        match="study style"
    ):

        make_engine(
            [
                {
                    "id": 1,
                    "minutes": 120,
                    "split": False
                }
            ],
            [study(1, 0, 120)]
        )


def test_complete_unsplittable_locked_sequence():

    locks = [
        study(1, 30, 55),
        rest(55, 60),
        study(1, 60, 85),
        rest(85, 90),
        study(1, 90, 100)
    ]

    engine = make_engine(
        [
            {
                "id": 1,
                "minutes": 60,
                "split": False
            }
        ],
        locks
    )

    result = engine.generate()

    assert result.blocks == tuple(locks)

    assert result.total_focus_minutes == 60

    assert result.total_break_minutes == 10


def test_partial_unsplittable_lock_rejected():

    with pytest.raises(
        ValueError,
        match="Partial locks"
    ):

        make_engine(
            [
                {
                    "id": 1,
                    "minutes": 60,
                    "split": False
                }
            ],
            [study(1, 30, 55)]
        )


def test_no_duplicate_locked_workload():

    engine = make_engine(
        [{"id": 1, "minutes": 50}],
        [study(1, 60, 85)]
    )

    result = engine.generate()

    assert result.total_focus_minutes == 50

    assert result.remaining_minutes[1] == 0


def test_locked_workload_exceeded():

    with pytest.raises(
        ValueError,
        match="workload"
    ):

        make_engine(
            [{"id": 1, "minutes": 20}],
            [study(1, 60, 85)]
        )


def test_overlapping_locks_rejected():

    with pytest.raises(
        ValueError,
        match="overlaps"
    ):

        make_engine(
            [
                {"id": 1, "minutes": 25},
                {"id": 2, "minutes": 25}
            ],
            [
                study(1, 30, 55),
                study(2, 40, 65)
            ]
        )


def test_locked_prerequisite_completed_first():

    lock = study(1, 30, 55)

    engine = make_engine(
        [
            {"id": 1, "minutes": 25},
            {"id": 2, "minutes": 25}
        ],
        [lock],
        dependencies=[(1, 2)]
    )

    result = engine.generate()

    dependent = next(
        block
        for block in result.blocks
        if block.task_id == 2
    )

    assert dependent.start >= (
        lock.end + timedelta(minutes=5)
    )


def test_impossible_locked_dependency():

    engine = make_engine(
        [
            {"id": 1, "minutes": 50},
            {"id": 2, "minutes": 25}
        ],
        [study(2, 0, 25)],
        dependencies=[(1, 2)]
    )

    with pytest.raises(
        ValueError,
        match="prerequisites"
    ):

        engine.generate()


def test_reserve_capacity_protected():

    with pytest.raises(
        ValueError,
        match="availability"
    ):

        make_engine(
            [{"id": 1, "minutes": 20}],
            [study(1, 80, 100)],
            windows=[(0, 100)],
            allocation=80
        )


def test_unsplittable_task_cannot_cross_lock():

    engine = make_engine(
        [
            {
                "id": 1,
                "minutes": 50,
                "split": False
            },
            {
                "id": 2,
                "minutes": 25
            }
        ],
        [study(2, 40, 65)],
        windows=[(0, 100)]
    )

    result = engine.generate()

    assert result.remaining_minutes[1] == 50


def test_splittable_task_can_use_separate_gaps():

    engine = make_engine(
        [
            {"id": 1, "minutes": 30},
            {"id": 2, "minutes": 25}
        ],
        [study(2, 20, 45)],
        windows=[(0, 65)]
    )

    result = engine.generate()

    blocks = [
        block
        for block in result.blocks
        if block.task_id == 1
    ]

    assert [block.minutes for block in blocks] == [
        15, 15
    ]

    assert result.remaining_minutes[1] == 0


def test_rest_protected_around_lock():

    lock = study(1, 30, 55)

    engine = make_engine(
        [
            {"id": 1, "minutes": 25},
            {"id": 2, "minutes": 100}
        ],
        [lock]
    )

    result = engine.generate()

    for block in result.blocks:

        if block.kind != "STUDY" or block == lock:

            continue

        if block.end <= lock.start:

            assert block.end <= (
                lock.start - timedelta(minutes=5)
            )

        elif block.start >= lock.end:

            assert block.start >= (
                lock.end + timedelta(minutes=5)
            )


def test_workload_conservation():

    engine = make_engine(
        [
            {"id": 1, "minutes": 75},
            {"id": 2, "minutes": 100}
        ],
        [study(1, 30, 55)]
    )

    result = engine.generate()

    assert (
        result.total_focus_minutes
        + result.total_unscheduled_minutes
    ) == 175


def test_repeated_generation():

    engine = make_engine(
        [{"id": 1, "minutes": 50}],
        [study(1, 60, 85)]
    )

    assert engine.generate() == engine.generate()
