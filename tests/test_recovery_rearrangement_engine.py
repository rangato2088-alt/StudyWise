
from datetime import timedelta

import pytest

from test_reserve_recovery_engine import (
    make_recovery,
    study,
    interval,
    NOW
)

from app.algorithms.recovery_rearrangement_engine import (
    RecoveryRearrangementEngine
)

from app.algorithms.schedule_change_detector import (
    ScheduleChangeDetector
)


def build_rearrangement(

    tasks,

    windows=None,

    reserves=(),

    retained=(),

    locked=(),

    dependencies=()

):

    original, ordinary, reserve_engine = make_recovery(

        tasks,

        windows=windows,

        reserves=reserves,

        retained=retained,

        dependencies=dependencies

    )

    baseline = reserve_engine.generate()

    engine = RecoveryRearrangementEngine(

        foundation=original.foundation,

        capacity_provider=original.provider,

        baseline=baseline,

        original_future_blocks=retained,

        locked_blocks=locked,

        reserve_windows=reserves

    )

    return original, baseline, engine


def urgent_scenario(locked=()):

    return build_rearrangement(

        [

            {

                "id": 1,

                "minutes": 25

            },

            {

                "id": 2,

                "minutes": 50,

                "split": False,

                "deadline": NOW
                + timedelta(minutes=55)

            }

        ],

        windows=[

            (0, 55),

            (90, 115)

        ],

        retained=[study(1, 0, 25)],

        locked=locked

    )


# ========================================
# BASIC REARRANGEMENT
# ========================================

def test_no_rearrangement_when_all_work_allocated():

    original, baseline, engine = build_rearrangement(

        [{"id": 1, "minutes": 25}],

        windows=[(0, 60)]

    )

    result = engine.generate()

    assert not result.improved

    assert result.selected_strategy == "BASELINE"

    assert result.attempts == ()

    assert result.final_unallocated_minutes == 0


def test_urgent_task_recovered():

    original, baseline, engine = urgent_scenario()

    result = engine.generate()

    assert result.previous_unallocated_minutes == 50

    assert result.final_unallocated_minutes == 0

    assert result.recovered_minutes == 50

    assert result.improved


def test_existing_task_allocation_preserved():

    original, baseline, engine = urgent_scenario()

    result = engine.generate()

    schedule = result.recovery.schedule

    assert schedule.remaining_minutes[1] == 0

    assert schedule.remaining_minutes[2] == 0

    assert schedule.total_focus_minutes == 75


def test_existing_session_moved():

    original, baseline, engine = urgent_scenario()

    result = engine.generate()

    changes = ScheduleChangeDetector.summarize(

        result.changes

    )

    assert changes["MOVE"] == 1


def test_urgent_deadline_protected():

    original, baseline, engine = urgent_scenario()

    result = engine.generate()

    deadline = NOW + timedelta(minutes=55)

    urgent = [

        block

        for block in result.recovery.schedule.blocks

        if block.kind == "STUDY"

        and block.task_id == 2

    ]

    assert sum(

        block.minutes for block in urgent

    ) == 50

    assert all(

        block.end <= deadline

        for block in urgent

    )


def test_all_three_strategies_attempted():

    original, baseline, engine = urgent_scenario()

    result = engine.generate()

    assert len(result.attempts) == 3

    assert {

        attempt[0]

        for attempt in result.attempts

    } == set(engine.STRATEGIES)


# ========================================
# STUDENT LOCK PROTECTION
# ========================================

def test_student_lock_never_moved():

    locked = study(1, 0, 25)

    original, baseline, engine = urgent_scenario(

        locked=[locked]

    )

    result = engine.generate()

    assert locked in result.recovery.schedule.blocks

    assert result.final_unallocated_minutes == 50

    assert not result.improved


def test_missing_original_lock_rejected():

    original, baseline, engine = urgent_scenario()

    engine.locked_blocks = (

        study(1, 90, 115),

    )

    with pytest.raises(

        ValueError,

        match="original schedule"

    ):

        engine.generate()


def test_historical_blocks_not_rearranged():

    original, baseline, engine = urgent_scenario()

    engine.original_future_blocks = (

        study(1, -30, -5),

    )

    with pytest.raises(

        ValueError,

        match="Historical blocks"

    ):

        engine.generate()


# ========================================
# QUALITY PROTECTION
# ========================================

def test_impossible_workload_keeps_baseline():

    original, baseline, engine = build_rearrangement(

        [

            {

                "id": 1,

                "minutes": 50,

                "split": False

            }

        ],

        windows=[(0, 25)]

    )

    result = engine.generate()

    assert not result.improved

    assert result.selected_strategy == "BASELINE"

    assert result.final_unallocated_minutes == 50


def test_no_task_allocation_worsens():

    original, baseline, engine = urgent_scenario()

    result = engine.generate()

    assert engine.protects_existing_workload(

        result.recovery

    )


def test_worse_candidate_rejected(monkeypatch):

    original, baseline, engine = urgent_scenario()

    original2, ordinary2, reserve_engine2 = make_recovery(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 50}

        ],

        windows=[(0, 10)],

        reserves=[]

    )

    worse_candidate = reserve_engine2.generate()

    monkeypatch.setattr(

        engine,

        "generate_candidate",

        lambda strategy: worse_candidate

    )

    result = engine.generate()

    assert not result.improved

    assert result.recovery == baseline

    assert all(

        attempt[1] == "REJECTED"

        for attempt in result.attempts

    )


def test_invalid_candidate_keeps_baseline(monkeypatch):

    original, baseline, engine = urgent_scenario()

    def invalid(strategy):

        raise ValueError(

            "Invalid recovery candidate."

        )

    monkeypatch.setattr(

        engine,

        "generate_candidate",

        invalid

    )

    result = engine.generate()

    assert result.recovery == baseline

    assert all(

        attempt[1] == "INVALID"

        for attempt in result.attempts

    )


def test_workload_conservation():

    original, baseline, engine = urgent_scenario()

    result = engine.generate()

    assert (

        result.recovery.schedule.total_focus_minutes

        + result.final_unallocated_minutes

    ) == 75


# ========================================
# DEPENDENCY AND CAPACITY PROTECTION
# ========================================

def test_dependencies_remain_valid():

    original, baseline, engine = build_rearrangement(

        [

            {"id": 1, "minutes": 50},

            {"id": 2, "minutes": 25}

        ],

        windows=[(0, 55), (90, 105)],

        dependencies=[(1, 2)]

    )

    result = engine.generate()

    task_order = [

        block.task_id

        for block in result.recovery.schedule.blocks

        if block.kind == "STUDY"

    ]

    assert task_order[:2] == [1, 1]


def test_no_overlapping_sessions():

    original, baseline, engine = urgent_scenario()

    result = engine.generate()

    blocks = result.recovery.schedule.blocks

    for first, second in zip(

        blocks,

        blocks[1:]

    ):

        assert first.end <= second.start


def test_original_schedule_unchanged():

    original, baseline, engine = urgent_scenario()

    previous_blocks = tuple(

        baseline.schedule.blocks

    )

    previous_windows = list(

        original.provider.normal_windows

    )

    engine.generate()

    assert baseline.schedule.blocks == previous_blocks

    assert original.provider.normal_windows == (

        previous_windows

    )


def test_repeatable_rearrangement():

    original, baseline, engine = urgent_scenario()

    assert engine.generate() == engine.generate()
