
from datetime import timedelta

import pytest

from test_continuous_scheduling_engine import (
    make_corrected_engine,
    NOW
)

from app.algorithms.ordinary_recovery_engine import (
    OrdinaryRecoveryEngine
)

from app.algorithms.reserve_recovery_engine import (
    ReserveRecoveryEngine
)

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.algorithms.focus_capacity import (
    StudyPattern
)


def interval(start, end):

    return RecoveryInterval(

        NOW + timedelta(minutes=start),

        NOW + timedelta(minutes=end)

    )


def study(task_id, start, end):

    return ScheduledBlock(

        kind="STUDY",

        start=NOW + timedelta(minutes=start),

        end=NOW + timedelta(minutes=end),

        task_id=task_id

    )


def make_recovery(

    tasks,

    windows=None,

    reserves=None,

    retained=(),

    dependencies=(),

    pattern=None,

    historical=()

):

    if windows is None:

        windows = [(0, 55), (90, 180)]

    if reserves is None:

        reserves = [interval(90, 180)]

    original = make_corrected_engine(

        tasks,

        windows=windows,

        dependencies=dependencies,

        pattern=pattern

    )

    ordinary = OrdinaryRecoveryEngine(

        foundation=original.foundation,

        capacity_provider=original.provider,

        retained_blocks=retained,

        reserve_windows=reserves

    ).generate()

    recovery = ReserveRecoveryEngine(

        foundation=original.foundation,

        capacity_provider=original.provider,

        ordinary_result=ordinary,

        reserve_windows=reserves,

        historical_blocks=historical

    )

    return original, ordinary, recovery


def reserve_blocks(result):

    return [

        block

        for block, capacity_kind

        in result.block_provenance

        if capacity_kind == "RESERVE"

    ]


# ========================================
# RESERVE PRIORITY
# ========================================

def test_reserve_unused_when_ordinary_sufficient():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 25}

    ])

    result = recovery.generate()

    assert result.reserve_consumed_minutes == 0

    assert result.remaining_reserve_minutes == 90

    assert result.schedule == ordinary.schedule


def test_reserve_used_when_ordinary_insufficient():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 100}

    ])

    result = recovery.generate()

    assert ordinary.schedule.total_focus_minutes == 50

    assert result.reserve_focus_minutes == 50

    assert result.unallocated_focus_minutes == 0


def test_unused_reserve_preserved():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 75}

    ])

    result = recovery.generate()

    assert result.reserve_focus_minutes == 25

    assert result.reserve_consumed_minutes == 25

    assert result.remaining_reserve_minutes == 65


def test_breaks_consume_reserve_capacity():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 100}

    ])

    result = recovery.generate()

    assert result.reserve_focus_minutes == 50

    assert result.reserve_break_minutes == 5

    assert result.reserve_consumed_minutes == 55

    assert result.remaining_reserve_minutes == 35


def test_no_available_reserve():

    original, ordinary, recovery = make_recovery(

        [{"id": 1, "minutes": 100}],

        windows=[(0, 55)],

        reserves=[]

    )

    result = recovery.generate()

    assert result.reserve_consumed_minutes == 0

    assert result.unallocated_focus_minutes == 50

    assert result.requires_rearrangement


# ========================================
# PROTECTION OF EXISTING SESSIONS
# ========================================

def test_all_ordinary_blocks_preserved():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 100}

    ])

    result = recovery.generate()

    assert all(

        block in result.schedule.blocks

        for block in ordinary.schedule.blocks

    )


def test_retained_calendar_session_preserved():

    retained = study(1, 0, 25)

    original, ordinary, recovery = make_recovery(

        [{"id": 1, "minutes": 100}],

        retained=[retained]

    )

    result = recovery.generate()

    assert retained in result.schedule.blocks


def test_capacity_provenance_preserved():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 100}

    ])

    result = recovery.generate()

    for block, capacity_kind in result.block_provenance:

        if block in ordinary.schedule.blocks:

            assert capacity_kind == "NORMAL"

        if capacity_kind == "RESERVE":

            assert block.start >= (

                NOW + timedelta(minutes=90)

            )

            assert block.end <= (

                NOW + timedelta(minutes=180)

            )


# ========================================
# WORKLOAD AND CAPACITY
# ========================================

def test_insufficient_combined_capacity():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 300}

    ])

    result = recovery.generate()

    assert result.unallocated_focus_minutes > 0

    assert result.requires_rearrangement


def test_workload_conservation():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 300}

    ])

    result = recovery.generate()

    assert (

        result.schedule.total_focus_minutes

        + result.unallocated_focus_minutes

    ) == 300


def test_reserve_capacity_conservation():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 100}

    ])

    result = recovery.generate()

    assert (

        result.reserve_consumed_minutes

        + result.remaining_reserve_minutes

    ) == 90


def test_no_overlapping_blocks():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 150}

    ])

    result = recovery.generate()

    for first, second in zip(

        result.schedule.blocks,

        result.schedule.blocks[1:]

    ):

        assert first.end <= second.start


# ========================================
# DEADLINES AND DEPENDENCIES
# ========================================

def test_deadline_prevents_reserve_use():

    original, ordinary, recovery = make_recovery([

        {

            "id": 1,

            "minutes": 100,

            "deadline": NOW + timedelta(minutes=80)

        }

    ])

    result = recovery.generate()

    assert result.reserve_focus_minutes == 0

    assert result.unallocated_focus_minutes == 50


def test_deadline_inside_reserve_window():

    deadline = NOW + timedelta(minutes=115)

    original, ordinary, recovery = make_recovery([

        {

            "id": 1,

            "minutes": 100,

            "deadline": deadline

        }

    ])

    result = recovery.generate()

    assert result.reserve_focus_minutes == 25

    assert all(

        block.end <= deadline

        for block in result.schedule.blocks

    )


def test_dependencies_across_capacity_types():

    original, ordinary, recovery = make_recovery(

        [

            {"id": 1, "minutes": 50},

            {"id": 2, "minutes": 50}

        ],

        dependencies=[(1, 2)]

    )

    result = recovery.generate()

    tasks = [

        block.task_id

        for block in result.schedule.blocks

        if block.kind == "STUDY"

    ]

    assert tasks == [1, 1, 2, 2]


# ========================================
# UNSPLITTABLE TASKS
# ========================================

def test_unsplittable_task_fits_reserve():

    original, ordinary, recovery = make_recovery(

        [

            {

                "id": 1,

                "minutes": 50,

                "split": False

            }

        ],

        windows=[(0, 30), (90, 180)]

    )

    result = recovery.generate()

    assert ordinary.schedule.total_focus_minutes == 0

    assert result.reserve_focus_minutes == 50

    assert result.reserve_break_minutes == 5


def test_unsplittable_task_cannot_cross_windows():

    original, ordinary, recovery = make_recovery(

        [

            {

                "id": 1,

                "minutes": 50,

                "split": False

            }

        ],

        windows=[(0, 30), (90, 120)],

        reserves=[interval(90, 120)]

    )

    result = recovery.generate()

    assert result.schedule.total_focus_minutes == 0

    assert result.unallocated_focus_minutes == 50


# ========================================
# STUDY PATTERNS
# ========================================

@pytest.mark.parametrize(

    "pattern, expected_focus, expected_break",

    [

        (StudyPattern(25, 5), [25, 25, 10], 10),

        (StudyPattern(35, 10), [35, 25], 10),

        (StudyPattern(50, 10), [50, 10], 10)

    ]

)
def test_reserve_respects_study_style(

    pattern,

    expected_focus,

    expected_break

):

    original, ordinary, recovery = make_recovery(

        [{"id": 1, "minutes": 60, "split": False}],

        windows=[(0, 30), (90, 180)],

        pattern=pattern

    )

    result = recovery.generate()

    focus = [

        block.minutes

        for block in reserve_blocks(result)

        if block.kind == "STUDY"

    ]

    assert focus == expected_focus

    assert result.reserve_break_minutes == expected_break


def test_rest_protected_at_capacity_boundary():

    original, ordinary, recovery = make_recovery(

        [{"id": 1, "minutes": 100}],

        windows=[(0, 145)],

        reserves=[interval(55, 145)]

    )

    result = recovery.generate()

    first_reserve_study = next(

        block

        for block in reserve_blocks(result)

        if block.kind == "STUDY"

    )

    last_ordinary_study = [

        block

        for block in ordinary.schedule.blocks

        if block.kind == "STUDY"

    ][-1]

    assert first_reserve_study.start >= (

        last_ordinary_study.end

        + timedelta(minutes=5)

    )


# ========================================
# HISTORICAL PROTECTION
# ========================================

def test_unreconciled_future_reserve_rejected():

    original, ordinary, recovery = make_recovery(

        [{"id": 1, "minutes": 100}],

        historical=[study(1, 90, 115)]

    )

    with pytest.raises(

        ValueError,

        match="reconciliation"

    ):

        recovery.generate()


def test_original_provider_unchanged():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 100}

    ])

    original_windows = list(

        original.provider.normal_windows

    )

    recovery.generate()

    assert original.provider.normal_windows == (

        original_windows

    )


def test_repeatable_generation():

    original, ordinary, recovery = make_recovery([

        {"id": 1, "minutes": 100}

    ])

    assert recovery.generate() == recovery.generate()
