
from datetime import timedelta

import pytest

from test_continuous_scheduling_engine import (
    make_corrected_engine,
    NOW
)

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval
)

from app.algorithms.recovery_capacity_reconciler import (
    RecoveryCapacityReconciler
)


Reconciler = RecoveryCapacityReconciler


def interval(start, end):

    return RecoveryInterval(

        NOW + timedelta(minutes=start),

        NOW + timedelta(minutes=end)

    )


def reconcile(
    normal=None,
    reserve=None,
    current=None,
    now=0
):

    return Reconciler.reconcile(

        original_normal=(
            normal if normal is not None
            else [interval(0, 240)]
        ),

        original_reserve=(
            reserve if reserve is not None
            else [interval(240, 300)]
        ),

        current_availability=(
            current if current is not None
            else [interval(0, 300)]
        ),

        now=NOW + timedelta(minutes=now)

    )


def test_original_capacity_preserved():

    result = reconcile()

    assert result.normal_minutes == 240

    assert result.reserve_minutes == 60


def test_elapsed_normal_capacity():

    result = reconcile(now=150)

    assert result.normal_minutes == 90

    assert result.reserve_minutes == 60


def test_elapsed_reserve_capacity():

    result = reconcile(now=270)

    assert result.normal_minutes == 0

    assert result.reserve_minutes == 30


def test_all_capacity_elapsed():

    result = reconcile(now=300)

    assert result.normal_minutes == 0

    assert result.reserve_minutes == 0


def test_reserve_boundary_not_shifted():

    result = reconcile(now=150)

    assert result.reserve_windows == (

        interval(240, 300),

    )


def test_removed_normal_availability():

    result = reconcile(

        current=[interval(60, 300)]

    )

    assert result.normal_minutes == 180

    assert result.reserve_minutes == 60

    assert result.removed_availability_minutes == 60


def test_removed_reserve_availability():

    result = reconcile(

        current=[interval(0, 270)]

    )

    assert result.normal_minutes == 240

    assert result.reserve_minutes == 30

    assert result.removed_availability_minutes == 30


def test_new_availability_detected():

    result = reconcile(

        current=[

            interval(0, 300),

            interval(360, 420)

        ]

    )

    assert result.new_availability_minutes == 60

    assert result.new_availability == (

        interval(360, 420),

    )


def test_new_availability_not_automatically_normal():

    result = reconcile(

        current=[interval(0, 360)]

    )

    assert result.normal_minutes == 240

    assert result.reserve_minutes == 60

    assert result.new_availability_minutes == 60


def test_all_availability_removed():

    result = reconcile(current=[])

    assert result.normal_minutes == 0

    assert result.reserve_minutes == 0

    assert result.removed_availability_minutes == 300


def test_elapsed_capacity_not_counted_as_removed():

    result = reconcile(now=150)

    assert result.removed_availability_minutes == 0


def test_overlapping_capacity_rejected():

    with pytest.raises(

        ValueError,

        match="overlap"

    ):

        reconcile(

            normal=[interval(0, 250)],

            reserve=[interval(240, 300)]

        )


def test_adjacent_capacity_boundaries_valid():

    result = reconcile(

        normal=[interval(0, 60)],

        reserve=[interval(60, 90)],

        current=[interval(0, 90)]

    )

    assert result.normal_minutes == 60

    assert result.reserve_minutes == 30


def test_overlapping_availability_not_double_counted():

    result = reconcile(

        current=[

            interval(0, 200),

            interval(100, 300)

        ]

    )

    assert result.normal_minutes == 240

    assert result.reserve_minutes == 60


def test_availability_gap_preserved():

    result = reconcile(

        current=[

            interval(0, 60),

            interval(90, 300)

        ]

    )

    assert result.normal_windows == (

        interval(0, 60),

        interval(90, 240)

    )

    assert result.removed_availability_minutes == 30


def test_removed_and_new_availability():

    result = reconcile(

        current=[interval(60, 360)]

    )

    assert result.normal_minutes == 180

    assert result.reserve_minutes == 60

    assert result.new_availability_minutes == 60

    assert result.removed_availability_minutes == 60


def test_no_original_capacity():

    result = reconcile(

        normal=[],

        reserve=[],

        current=[interval(0, 60)]

    )

    assert result.normal_minutes == 0

    assert result.reserve_minutes == 0

    assert result.new_availability_minutes == 60


def test_current_capacity_conservation():

    result = reconcile(

        current=[interval(60, 360)],

        now=90

    )

    assert (

        result.normal_minutes

        + result.reserve_minutes

        + result.new_availability_minutes

    ) == 270


def test_original_inputs_unchanged():

    normal = [interval(0, 240)]

    reserve = [interval(240, 300)]

    current = [interval(0, 300)]

    reconcile(

        normal=normal,

        reserve=reserve,

        current=current,

        now=150

    )

    assert normal == [interval(0, 240)]

    assert reserve == [interval(240, 300)]

    assert current == [interval(0, 300)]


def test_repeated_reconciliation():

    assert reconcile(now=150) == reconcile(now=150)


def test_partial_minute_current_time():

    result = Reconciler.reconcile(

        [interval(0, 240)],

        [interval(240, 300)],

        [interval(0, 300)],

        NOW + timedelta(minutes=150, seconds=30)

    )

    assert result.normal_minutes == 89

    assert result.reserve_minutes == 60


def test_provider_uses_reconciled_capacity():

    engine = make_corrected_engine(

        [{"id": 1, "minutes": 60}],

        windows=[(0, 300)],

        allocation=80

    )

    result = reconcile(now=150)

    provider = Reconciler.build_provider(

        engine.provider,

        result

    )

    assert provider.normal_windows[0].minutes == 90

    assert provider.reserve_windows[0].minutes == 60


def test_original_provider_not_modified():

    engine = make_corrected_engine(

        [{"id": 1, "minutes": 60}],

        windows=[(0, 300)],

        allocation=80

    )

    original = list(

        engine.provider.normal_windows

    )

    Reconciler.build_provider(

        engine.provider,

        reconcile(now=150)

    )

    assert engine.provider.normal_windows == original


def test_provider_cache_cleared():

    engine = make_corrected_engine(

        [{"id": 1, "minutes": 60}],

        windows=[(0, 300)],

        allocation=80

    )

    engine.provider.get_focus_capacity()

    assert engine.provider._cache

    provider = Reconciler.build_provider(

        engine.provider,

        reconcile(now=150)

    )

    assert provider._cache == {}

    assert engine.provider._cache
