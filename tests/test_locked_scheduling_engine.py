
from datetime import timedelta

import pytest

from test_advanced_scheduling_engine import (
    make_engine,
    NOW
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.algorithms.locked_scheduling_engine import (
    LockedSchedulingEngine
)


def locked_study(task_id, start, end):

    return ScheduledBlock(

        "STUDY",

        NOW + timedelta(minutes=start),

        NOW + timedelta(minutes=end),

        task_id

    )


def make_locked_engine(
    tasks,
    locks=(),
    dependencies=(),
    allocation=100
):

    base = make_engine(

        tasks,

        dependencies=dependencies,

        allocation=allocation

    )

    return LockedSchedulingEngine(

        base.foundation,

        base.provider,

        locks

    )


def test_schedule_without_locks():

    engine = make_locked_engine([

        {"id": 1, "minutes": 60}

    ])

    result = engine.generate()

    assert result.total_focus_minutes == 60


def test_locked_session_preserved():

    lock = locked_study(1, 30, 55)

    engine = make_locked_engine(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 50}

        ],

        [lock]

    )

    result = engine.generate()

    assert lock in result.blocks


def test_locked_session_time_unchanged():

    lock = locked_study(1, 60, 85)

    engine = make_locked_engine(

        [{"id": 1, "minutes": 25}],

        [lock]

    )

    result = engine.generate()

    assert result.blocks == (lock,)


def test_no_double_allocation():

    lock = locked_study(1, 60, 85)

    engine = make_locked_engine(

        [{"id": 1, "minutes": 50}],

        [lock]

    )

    result = engine.generate()

    assert result.total_focus_minutes == 50

    assert result.remaining_minutes[1] == 0


def test_locked_blocks_do_not_overlap():

    engine = make_locked_engine(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25}

        ],

        [

            locked_study(1, 30, 55),

            locked_study(2, 60, 85)

        ]

    )

    result = engine.generate()

    for first, second in zip(

        result.blocks,

        result.blocks[1:]

    ):

        assert first.end <= second.start


def test_conflicting_locks_rejected():

    with pytest.raises(ValueError, match="overlaps"):

        make_locked_engine(

            [

                {"id": 1, "minutes": 25},

                {"id": 2, "minutes": 25}

            ],

            [

                locked_study(1, 30, 55),

                locked_study(2, 40, 65)

            ]

        )


def test_locked_workload_exceeded():

    with pytest.raises(ValueError, match="workload"):

        make_locked_engine(

            [{"id": 1, "minutes": 20}],

            [locked_study(1, 30, 55)]

        )


def test_unknown_locked_task():

    with pytest.raises(ValueError, match="Invalid locked task"):

        make_locked_engine(

            [{"id": 1, "minutes": 25}],

            [locked_study(99, 30, 55)]

        )


def test_past_lock_rejected():

    with pytest.raises(ValueError, match="past"):

        make_locked_engine(

            [{"id": 1, "minutes": 25}],

            [locked_study(1, -30, -5)]

        )


def test_reserve_protected():

    with pytest.raises(ValueError, match="availability"):

        make_locked_engine(

            [{"id": 1, "minutes": 15}],

            [locked_study(1, 100, 115)],

            allocation=80

        )


def test_locked_deadline_enforced():

    with pytest.raises(ValueError, match="deadline"):

        make_locked_engine(

            [

                {

                    "id": 1,

                    "minutes": 25,

                    "deadline": NOW + timedelta(minutes=40)

                }

            ],

            [locked_study(1, 30, 55)]

        )


def test_unsplittable_lock():

    lock = locked_study(1, 30, 90)

    engine = make_locked_engine(

        [

            {

                "id": 1,

                "minutes": 60,

                "split": False

            }

        ],

        [lock]

    )

    result = engine.generate()

    assert result.blocks == (lock,)

    assert result.remaining_minutes[1] == 0


def test_partial_unsplittable_lock_rejected():

    with pytest.raises(ValueError, match="Unsplittable|unsplittable"):

        make_locked_engine(

            [

                {

                    "id": 1,

                    "minutes": 60,

                    "split": False

                }

            ],

            [locked_study(1, 30, 55)]

        )


def test_prerequisite_before_locked_session():

    lock = locked_study(2, 60, 85)

    engine = make_locked_engine(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25}

        ],

        [lock],

        dependencies=[(1, 2)]

    )

    result = engine.generate()

    assert result.blocks[0].task_id == 1

    assert result.blocks[0].end <= lock.start

    assert lock in result.blocks


def test_impossible_locked_dependency():

    engine = make_locked_engine(

        [

            {"id": 1, "minutes": 60},

            {"id": 2, "minutes": 25}

        ],

        [locked_study(2, 0, 25)],

        dependencies=[(1, 2)]

    )

    with pytest.raises(ValueError, match="prerequisites"):

        engine.generate()


def test_locked_prerequisite_unlocks_dependent():

    lock = locked_study(1, 30, 55)

    engine = make_locked_engine(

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

    assert dependent.start >= lock.end


def test_free_windows():

    engine = make_locked_engine(

        [{"id": 1, "minutes": 25}],

        [locked_study(1, 30, 55)]

    )

    assert engine.get_free_windows() == [

        (

            NOW,

            NOW + timedelta(minutes=30)

        ),

        (

            NOW + timedelta(minutes=55),

            NOW + timedelta(minutes=120)

        )

    ]


def test_locked_break_preserved():

    lock = ScheduledBlock(

        "BREAK",

        NOW + timedelta(minutes=30),

        NOW + timedelta(minutes=35)

    )

    engine = make_locked_engine(

        [{"id": 1, "minutes": 50}],

        [lock]

    )

    assert lock in engine.generate().blocks


def test_workload_conservation():

    engine = make_locked_engine(

        [

            {"id": 1, "minutes": 75},

            {"id": 2, "minutes": 75}

        ],

        [locked_study(1, 30, 55)]

    )

    result = engine.generate()

    assert (

        result.total_focus_minutes

        + result.total_unscheduled_minutes

    ) == 150


def test_repeated_generation():

    engine = make_locked_engine(

        [{"id": 1, "minutes": 50}],

        [locked_study(1, 30, 55)]

    )

    assert engine.generate() == engine.generate()
