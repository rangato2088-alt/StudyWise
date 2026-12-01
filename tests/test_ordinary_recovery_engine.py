
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.algorithms.ordinary_recovery_engine import (
    OrdinaryRecoveryEngine
)

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.services.focus_capacity_service import (
    CapacityWindow
)


NOW = datetime(2026, 12, 1, 8, 0)


def study(task_id, start, end):

    return ScheduledBlock(

        kind="STUDY",

        start=NOW + timedelta(minutes=start),

        end=NOW + timedelta(minutes=end),

        task_id=task_id

    )


def window(start, end):

    return CapacityWindow(

        NOW + timedelta(minutes=start),

        NOW + timedelta(minutes=end),

        "NORMAL"

    )


def reserve(start, end):

    return RecoveryInterval(

        NOW + timedelta(minutes=start),

        NOW + timedelta(minutes=end)

    )


def make_engine(

    normal=None,

    retained=(),

    locked=(),

    reserves=()

):

    provider = SimpleNamespace(

        now=NOW,

        normal_windows=(
            normal if normal is not None
            else [window(0, 180)]
        ),

        _cache={}

    )

    foundation = {

        "pending_task_ids": [1],

        "completed_task_ids": []

    }

    return OrdinaryRecoveryEngine(

        foundation=foundation,

        capacity_provider=provider,

        retained_blocks=retained,

        locked_blocks=locked,

        reserve_windows=reserves

    )


def test_valid_retained_session():

    engine = make_engine(

        retained=[study(1, 0, 25)]

    )

    engine.validate_protected_blocks()


def test_protected_student_lock_preserved():

    block = study(1, 0, 25)

    engine = make_engine(

        retained=[block],

        locked=[block]

    )

    engine.validate_protected_blocks()


def test_missing_student_lock_rejected():

    engine = make_engine(

        locked=[study(1, 0, 25)]

    )

    with pytest.raises(

        ValueError,

        match="student lock"

    ):

        engine.validate_protected_blocks()


def test_elapsed_block_rejected():

    engine = make_engine(

        retained=[study(1, -30, -5)]

    )

    with pytest.raises(

        ValueError,

        match="Elapsed blocks"

    ):

        engine.validate_protected_blocks()


def test_reserve_block_not_retained_as_study():

    block = ScheduledBlock(

        kind="RESERVE",

        start=NOW,

        end=NOW + timedelta(minutes=25)

    )

    engine = make_engine(

        retained=[block]

    )

    with pytest.raises(ValueError):

        engine.validate_protected_blocks()


def test_reserve_excluded_from_normal_provider():

    engine = make_engine(

        reserves=[reserve(120, 180)]

    )

    provider = engine.get_normal_provider()

    assert len(provider.normal_windows) == 1

    assert provider.normal_windows[0].end == (

        NOW + timedelta(minutes=120)

    )


def test_middle_reserve_splits_window():

    engine = make_engine(

        reserves=[reserve(60, 90)]

    )

    provider = engine.get_normal_provider()

    assert len(provider.normal_windows) == 2

    assert provider.normal_windows[0].end == (

        NOW + timedelta(minutes=60)

    )

    assert provider.normal_windows[1].start == (

        NOW + timedelta(minutes=90)

    )


def test_original_provider_unchanged():

    engine = make_engine(

        reserves=[reserve(120, 180)]

    )

    original = list(

        engine.provider.normal_windows

    )

    provider = engine.get_normal_provider()

    assert provider is not engine.provider

    assert engine.provider.normal_windows == original


def test_expired_availability_excluded():

    engine = make_engine(

        normal=[window(-60, -30)]

    )

    provider = engine.get_normal_provider()

    assert provider.normal_windows == []


def test_fully_reserved_capacity():

    engine = make_engine(

        reserves=[reserve(0, 180)]

    )

    provider = engine.get_normal_provider()

    assert provider.normal_windows == []


def test_remaining_workload_accounting():

    engine = make_engine(

        retained=[study(1, 0, 25)]

    )

    existing_engine = SimpleNamespace(

        units={

            1: SimpleNamespace(

                remaining_focus_minutes=60,

                splitting_allowed=True

            )

        }

    )

    result = engine.calculate_workload(

        existing_engine

    )[0]

    assert result.retained_minutes == 25

    assert result.unallocated_minutes == 35


def test_unsplittable_partial_workload():

    engine = make_engine(

        retained=[study(1, 0, 25)]

    )

    existing_engine = SimpleNamespace(

        units={

            1: SimpleNamespace(

                remaining_focus_minutes=60,

                splitting_allowed=False

            )

        }

    )

    result = engine.calculate_workload(

        existing_engine

    )[0]

    assert result.requires_rearrangement


def test_excess_retained_workload():

    engine = make_engine(

        retained=[study(1, 0, 25)]

    )

    existing_engine = SimpleNamespace(

        units={

            1: SimpleNamespace(

                remaining_focus_minutes=15,

                splitting_allowed=True

            )

        }

    )

    result = engine.calculate_workload(

        existing_engine

    )[0]

    assert result.excess_minutes == 10

    assert result.requires_rearrangement
