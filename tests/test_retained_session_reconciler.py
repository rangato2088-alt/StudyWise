
from datetime import timedelta

import pytest

from test_continuous_scheduling_engine import (
    make_corrected_engine,
    NOW
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.algorithms.focus_capacity import (
    StudyPattern
)

from app.algorithms.retained_session_reconciler import (
    RetainedSessionReconciler
)


def item(

    block_id,

    task_id,

    start,

    end,

    kind="STUDY",

    capacity="NORMAL",

    locked=False,

    activity=False

):

    return {

        "approved_block_id": block_id,

        "block": ScheduledBlock(

            kind,

            NOW + timedelta(minutes=start),

            NOW + timedelta(minutes=end),

            task_id

        ),

        "capacity_kind": capacity,

        "is_locked": locked,

        "has_activity": activity

    }


def make_reconciler(

    tasks,

    windows=None,

    allocation=100,

    dependencies=(),

    pattern=None

):

    engine = make_corrected_engine(

        tasks,

        windows=windows,

        allocation=allocation,

        dependencies=dependencies,

        pattern=pattern

    )

    return RetainedSessionReconciler(

        engine.foundation,

        engine.provider

    )


def test_valid_session_retained():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    session = item(1, 1, 0, 25)

    result = reconciler.reconcile([session])

    assert result.retained == (session,)

    assert result.released == ()

    assert result.can_continue


def test_empty_schedule():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    result = reconciler.reconcile([])

    assert result.retained == ()

    assert result.can_continue


def test_deleted_or_unknown_task_released():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    result = reconciler.reconcile([

        item(1, 999, 0, 25)

    ])

    assert len(result.released) == 1

    assert not result.retained


def test_reduced_workload():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 15}

    ])

    result = reconciler.reconcile([

        item(1, 1, 0, 25)

    ])

    assert result.released_focus_minutes == 25

    assert result.retained_focus_minutes == 0


def test_changed_deadline():

    reconciler = make_reconciler([

        {

            "id": 1,

            "minutes": 60,

            "deadline": NOW + timedelta(minutes=30)

        }

    ])

    result = reconciler.reconcile([

        item(1, 1, 20, 45)

    ])

    assert len(result.released) == 1


def test_removed_availability():

    reconciler = make_reconciler(

        [{"id": 1, "minutes": 60}],

        windows=[(60, 120)]

    )

    result = reconciler.reconcile([

        item(1, 1, 0, 25)

    ])

    assert len(result.released) == 1


def test_changed_study_pattern():

    reconciler = make_reconciler(

        [{"id": 1, "minutes": 60}],

        pattern=StudyPattern(25, 5)

    )

    result = reconciler.reconcile([

        item(1, 1, 0, 50)

    ])

    assert len(result.released) == 1


def test_valid_locked_session_preserved():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    session = item(

        1, 1, 0, 25,

        locked=True

    )

    result = reconciler.reconcile([session])

    assert result.retained == (session,)

    assert result.can_continue


def test_invalid_locked_session_conflict():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 15}

    ])

    result = reconciler.reconcile([

        item(1, 1, 0, 25, locked=True)

    ])

    assert len(result.conflicts) == 1

    assert not result.released

    assert not result.can_continue


def test_already_used_session_released():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    result = reconciler.reconcile([

        item(1, 1, 0, 25, activity=True)

    ])

    assert len(result.released) == 1

    assert not result.retained


def test_historical_session_not_retained():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    result = reconciler.reconcile([

        item(1, 1, -30, -5)

    ])

    assert not result.retained


def test_normal_capacity_provenance():

    reconciler = make_reconciler(

        [{"id": 1, "minutes": 60}],

        windows=[(0, 100)],

        allocation=80

    )

    result = reconciler.reconcile([

        item(1, 1, 80, 100)

    ])

    assert len(result.released) == 1


def test_existing_reserve_booking_preserved():

    reconciler = make_reconciler(

        [{"id": 1, "minutes": 20}],

        windows=[(0, 100)],

        allocation=80

    )

    session = item(

        1, 1, 80, 100,

        capacity="RESERVE"

    )

    result = reconciler.reconcile([session])

    assert result.retained == (session,)


def test_locked_reserve_booking_preserved():

    reconciler = make_reconciler(

        [{"id": 1, "minutes": 20}],

        windows=[(0, 100)],

        allocation=80

    )

    session = item(

        1, 1, 80, 100,

        capacity="RESERVE",

        locked=True

    )

    result = reconciler.reconcile([session])

    assert result.retained == (session,)

    assert result.can_continue


def test_unsplittable_partial_group_released():

    reconciler = make_reconciler([

        {

            "id": 1,

            "minutes": 50,

            "split": False

        }

    ])

    result = reconciler.reconcile([

        item(1, 1, 0, 25)

    ])

    assert not result.retained

    assert result.released_focus_minutes == 25


def test_unsplittable_complete_group_retained():

    reconciler = make_reconciler([

        {

            "id": 1,

            "minutes": 50,

            "split": False

        }

    ])

    sessions = [

        item(1, 1, 0, 25),

        item(2, None, 25, 30, kind="BREAK"),

        item(3, 1, 30, 55)

    ]

    result = reconciler.reconcile(sessions)

    assert len(result.retained) == 3

    assert result.retained_focus_minutes == 50


def test_dependency_order_preserved():

    reconciler = make_reconciler(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)]

    )

    result = reconciler.reconcile([

        item(1, 1, 0, 25),

        item(2, 2, 30, 55)

    ])

    assert result.retained_focus_minutes == 50


def test_unfinished_prerequisite_released():

    reconciler = make_reconciler(

        [

            {"id": 1, "minutes": 50},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)]

    )

    result = reconciler.reconcile([

        item(1, 2, 30, 55)

    ])

    assert len(result.released) == 1


def test_locked_dependent_retried():

    reconciler = make_reconciler(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)]

    )

    result = reconciler.reconcile([

        item(1, 1, 0, 25),

        item(2, 2, 30, 55, locked=True)

    ])

    assert result.can_continue

    assert result.retained_focus_minutes == 50


def test_overlapping_sessions_reconciled():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 25},

        {"id": 2, "minutes": 25}

    ])

    result = reconciler.reconcile([

        item(1, 1, 0, 25),

        item(2, 2, 10, 35)

    ])

    assert len(result.retained) == 1

    assert len(result.released) == 1


def test_lock_prioritized_over_unlocked_session():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 25},

        {"id": 2, "minutes": 25}

    ])

    locked = item(

        2, 2, 10, 35,

        locked=True

    )

    result = reconciler.reconcile([

        item(1, 1, 0, 25),

        locked

    ])

    assert locked in result.retained

    assert result.can_continue


def test_orphan_break_released():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    result = reconciler.reconcile([

        item(1, None, 25, 30, kind="BREAK")

    ])

    assert not result.retained

    assert len(result.released) == 1


def test_duplicate_block_rejected():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    session = item(1, 1, 0, 25)

    with pytest.raises(ValueError):

        reconciler.reconcile([session, session])


def test_original_calendar_unchanged():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    sessions = [

        item(1, 1, 0, 25)

    ]

    original = [dict(session) for session in sessions]

    reconciler.reconcile(sessions)

    assert sessions == original


def test_repeatable_reconciliation():

    reconciler = make_reconciler([

        {"id": 1, "minutes": 60}

    ])

    sessions = [

        item(1, 1, 0, 25)

    ]

    assert (

        reconciler.reconcile(sessions)

        == reconciler.reconcile(sessions)

    )
