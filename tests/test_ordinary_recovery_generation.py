
from datetime import timedelta

import pytest

from test_continuous_scheduling_engine import (
    make_corrected_engine,
    study_blocks,
    NOW
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.algorithms.focus_capacity import (
    StudyPattern
)

from app.algorithms.ordinary_recovery_engine import (
    OrdinaryRecoveryEngine
)

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval
)

from app.algorithms.schedule_change_detector import (
    ScheduleChangeDetector
)

from app.algorithms.continuous_schedule_validator import (
    ContinuousScheduleValidator
)


def block(kind, start, end, task_id=None):

    return ScheduledBlock(

        kind=kind,

        start=NOW + timedelta(minutes=start),

        end=NOW + timedelta(minutes=end),

        task_id=task_id

    )


def study(task_id, start, end):

    return block(
        "STUDY",
        start,
        end,
        task_id
    )


def rest(start, end):

    return block(
        "BREAK",
        start,
        end
    )


def make_recovery(

    tasks,

    windows=None,

    retained=(),

    locked=(),

    reserves=(),

    dependencies=(),

    allocation=100,

    pattern=None,

    strategy="DYNAMIC_PRIORITY"

):

    original = make_corrected_engine(

        tasks,

        windows=windows,

        pattern=pattern,

        dependencies=dependencies,

        allocation=allocation,

        strategy=strategy

    )

    recovery = OrdinaryRecoveryEngine(

        foundation=original.foundation,

        capacity_provider=original.provider,

        retained_blocks=retained,

        locked_blocks=locked,

        reserve_windows=reserves,

        strategy=strategy

    )

    return original, recovery


# ========================================
# BASIC RECOVERY
# ========================================

def test_recovery_without_existing_sessions():

    original, recovery = make_recovery([

        {"id": 1, "minutes": 60}

    ])

    result = recovery.generate()

    assert result.schedule.total_focus_minutes == 60

    assert result.retained_focus_minutes == 0

    assert result.added_focus_minutes == 60

    assert result.unallocated_focus_minutes == 0


def test_existing_session_preserved():

    retained = study(1, 0, 25)

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 60}],

        retained=[retained]

    )

    result = recovery.generate()

    assert retained in result.schedule.blocks

    assert result.retained_focus_minutes == 25

    assert result.added_focus_minutes == 35


def test_multiple_existing_sessions_preserved():

    retained = [

        study(1, 0, 25),

        rest(25, 30),

        study(1, 30, 55)

    ]

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 75}],

        retained=retained

    )

    result = recovery.generate()

    assert all(

        item in result.schedule.blocks

        for item in retained

    )

    assert result.retained_focus_minutes == 50

    assert result.added_focus_minutes == 25


def test_fully_allocated_task_not_duplicated():

    retained = study(1, 0, 25)

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 25}],

        retained=[retained]

    )

    result = recovery.generate()

    assert result.added_focus_minutes == 0

    assert result.schedule.total_focus_minutes == 25

    assert result.unallocated_focus_minutes == 0


def test_insufficient_free_capacity():

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 120}],

        windows=[(0, 60)]

    )

    result = recovery.generate()

    assert result.schedule.total_focus_minutes == 50

    assert result.unallocated_focus_minutes == 70

    assert result.requires_rearrangement


# ========================================
# RESERVE PROTECTION
# ========================================

def test_original_allocation_limit_preserved():

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 200}],

        windows=[(0, 100)],

        allocation=80

    )

    result = recovery.generate()

    normal_end = (

        original.provider.normal_windows[0].end

    )

    assert all(

        item.end <= normal_end

        for item in result.schedule.blocks

    )


def test_explicit_reserve_interval_protected():

    reserve = RecoveryInterval(

        NOW + timedelta(minutes=60),

        NOW + timedelta(minutes=120)

    )

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 120}],

        windows=[(0, 120)],

        reserves=[reserve]

    )

    result = recovery.generate()

    assert result.schedule.total_focus_minutes == 50

    assert all(

        item.end <= reserve.start

        for item in result.schedule.blocks

    )


def test_no_ordinary_capacity_available():

    reserve = RecoveryInterval(

        NOW,

        NOW + timedelta(minutes=120)

    )

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 60}],

        windows=[(0, 120)],

        reserves=[reserve]

    )

    result = recovery.generate()

    assert result.schedule.total_focus_minutes == 0

    assert result.unallocated_focus_minutes == 60


# ========================================
# STUDENT LOCK PROTECTION
# ========================================

def test_student_lock_preserved():

    locked = study(1, 60, 85)

    original, recovery = make_recovery(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 50}

        ],

        retained=[locked],

        locked=[locked]

    )

    result = recovery.generate()

    assert locked in result.schedule.blocks

    assert result.schedule.total_focus_minutes == 75


def test_overlapping_retained_sessions_rejected():

    original, recovery = make_recovery(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25}

        ],

        retained=[

            study(1, 0, 25),

            study(2, 15, 40)

        ]

    )

    with pytest.raises(ValueError):

        recovery.generate()


# ========================================
# UNSPLITTABLE TASKS
# ========================================

def test_unsplittable_task_with_suitable_window():

    original, recovery = make_recovery(

        [

            {

                "id": 1,

                "minutes": 50,

                "split": False

            }

        ],

        windows=[(0, 55)]

    )

    result = recovery.generate()

    assert result.schedule.total_focus_minutes == 50

    assert result.schedule.total_break_minutes == 5


def test_unsplittable_task_not_fragmented():

    original, recovery = make_recovery(

        [

            {

                "id": 1,

                "minutes": 30,

                "split": False

            }

        ],

        windows=[(0, 15), (60, 75)]

    )

    result = recovery.generate()

    assert result.schedule.total_focus_minutes == 0

    assert result.unallocated_focus_minutes == 30


def test_partial_unsplittable_retention_rejected():

    original, recovery = make_recovery(

        [

            {

                "id": 1,

                "minutes": 50,

                "split": False

            }

        ],

        retained=[study(1, 0, 25)]

    )

    with pytest.raises(ValueError):

        recovery.generate()


# ========================================
# ACADEMIC DEPENDENCIES
# ========================================

def test_dependency_order_preserved():

    original, recovery = make_recovery(

        [

            {"id": 1, "minutes": 50},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)]

    )

    result = recovery.generate()

    assert [

        item.task_id

        for item in study_blocks(result.schedule)

    ] == [1, 1, 2]


def test_retained_prerequisite_processed():

    retained = study(1, 0, 25)

    original, recovery = make_recovery(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)],

        retained=[retained]

    )

    result = recovery.generate()

    blocks = study_blocks(result.schedule)

    assert [

        item.task_id

        for item in blocks

    ] == [1, 2]

    assert blocks[1].start >= (

        retained.end + timedelta(minutes=5)

    )


def test_invalid_retained_dependency_rejected():

    original, recovery = make_recovery(

        [

            {"id": 1, "minutes": 50},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)],

        retained=[study(2, 0, 25)]

    )

    with pytest.raises(

        ValueError,

        match="prerequisites"

    ):

        recovery.generate()


# ========================================
# DEADLINE PROTECTION
# ========================================

def test_deadline_respected():

    deadline = NOW + timedelta(minutes=40)

    original, recovery = make_recovery([

        {

            "id": 1,

            "minutes": 60,

            "deadline": deadline

        }

    ])

    result = recovery.generate()

    assert result.schedule.total_focus_minutes == 35

    assert all(

        item.end <= deadline

        for item in result.schedule.blocks

    )


def test_overdue_task_not_allocated():

    original, recovery = make_recovery([

        {

            "id": 1,

            "minutes": 60,

            "deadline": NOW - timedelta(minutes=1)

        }

    ])

    result = recovery.generate()

    assert result.schedule.total_focus_minutes == 0

    assert result.unallocated_focus_minutes == 60


# ========================================
# STUDY STYLE PROTECTION
# ========================================

@pytest.mark.parametrize(

    "pattern,expected_focus,expected_breaks",

    [

        (StudyPattern(25, 5), [25, 25, 10], 10),

        (StudyPattern(35, 10), [35, 25], 10),

        (StudyPattern(50, 10), [50, 10], 10)

    ]

)
def test_all_study_patterns(

    pattern,

    expected_focus,

    expected_breaks

):

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 60}],

        pattern=pattern

    )

    result = recovery.generate()

    assert [

        item.minutes

        for item in study_blocks(result.schedule)

    ] == expected_focus

    assert result.schedule.total_break_minutes == (

        expected_breaks

    )


# ========================================
# WORKLOAD AND CHANGE ACCOUNTING
# ========================================

def test_workload_conservation():

    original, recovery = make_recovery(

        [

            {"id": 1, "minutes": 120},

            {"id": 2, "minutes": 90}

        ],

        retained=[study(1, 0, 25)]

    )

    result = recovery.generate()

    assert (

        result.retained_focus_minutes

        + result.added_focus_minutes

        + result.unallocated_focus_minutes

    ) == 210


def test_no_existing_sessions_moved_or_removed():

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 60}],

        retained=[study(1, 0, 25)]

    )

    result = recovery.generate()

    changes = ScheduleChangeDetector.summarize(

        result.changes

    )

    assert changes["KEEP"] == 1

    assert changes["MOVE"] == 0

    assert changes["REMOVE"] == 0

    assert changes["ADD"] > 0


def test_original_inputs_unchanged():

    retained = [study(1, 0, 25)]

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 60}],

        retained=retained

    )

    original_windows = list(

        original.provider.normal_windows

    )

    recovery.generate()

    assert original.provider.normal_windows == (

        original_windows

    )

    assert retained == [study(1, 0, 25)]

    assert original.units[1].remaining_focus_minutes == 60


def test_no_overlapping_recovery_blocks():

    original, recovery = make_recovery(

        [

            {"id": 1, "minutes": 75},

            {"id": 2, "minutes": 50}

        ],

        retained=[study(1, 60, 85)]

    )

    result = recovery.generate()

    for first, second in zip(

        result.schedule.blocks,

        result.schedule.blocks[1:]

    ):

        assert first.end <= second.start


def test_complete_schedule_validation():

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 60}],

        retained=[study(1, 0, 25)]

    )

    result = recovery.generate()

    assert ContinuousScheduleValidator.validate(

        result.schedule,

        original.foundation,

        original.provider

    )


def test_repeatable_recovery_generation():

    original, recovery = make_recovery(

        [{"id": 1, "minutes": 60}],

        retained=[study(1, 0, 25)]

    )

    assert recovery.generate() == recovery.generate()
