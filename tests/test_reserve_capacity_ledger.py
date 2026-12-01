
from datetime import timedelta

import pytest

from test_continuous_scheduling_engine import NOW

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval
)

from app.algorithms.reserve_capacity_ledger import (
    ReserveCapacityLedger
)


def interval(start, end):

    return RecoveryInterval(

        NOW + timedelta(minutes=start),

        NOW + timedelta(minutes=end)

    )


def block(kind, start, end, task_id=None):

    return ScheduledBlock(

        kind=kind,

        start=NOW + timedelta(minutes=start),

        end=NOW + timedelta(minutes=end),

        task_id=task_id

    )


def study(start, end):

    return block("STUDY", start, end, 1)


def rest(start, end):

    return block("BREAK", start, end)


def ledger():

    return ReserveCapacityLedger([
        interval(60, 120)
    ])


def calculate(occupied=(), now=0):

    return ledger().calculate(

        occupied,

        NOW + timedelta(minutes=now)

    )


def test_no_reserve_capacity():

    result = ReserveCapacityLedger([]).calculate(
        [],
        NOW
    )

    assert result.remaining_reserve_minutes == 0

    assert result.original_reserve_minutes == 0


def test_unused_reserve_preserved():

    result = calculate()

    assert result.original_reserve_minutes == 60

    assert result.remaining_reserve_minutes == 60

    assert result.occupied_reserve_minutes == 0


def test_partial_reserve_consumption():

    result = calculate([
        study(60, 85)
    ])

    assert result.occupied_reserve_minutes == 25

    assert result.remaining_reserve_minutes == 35


def test_break_consumes_reserve():

    result = calculate([

        study(60, 85),

        rest(85, 90)

    ])

    assert result.occupied_reserve_minutes == 30

    assert result.remaining_reserve_minutes == 30


def test_normal_study_does_not_consume_reserve():

    result = calculate([
        study(0, 25)
    ])

    assert result.occupied_reserve_minutes == 0

    assert result.remaining_reserve_minutes == 60


def test_elapsed_reserve_unavailable():

    result = calculate(now=90)

    assert result.elapsed_unused_minutes == 30

    assert result.remaining_reserve_minutes == 30


def test_fully_elapsed_reserve():

    result = calculate(now=120)

    assert result.remaining_reserve_minutes == 0

    assert result.elapsed_unused_minutes == 60


def test_fully_occupied_reserve():

    result = calculate([

        study(60, 85),

        rest(85, 90),

        study(90, 115),

        rest(115, 120)

    ])

    assert result.occupied_reserve_minutes == 60

    assert result.remaining_reserve_minutes == 0


def test_reserve_placeholder_not_occupied():

    result = calculate([
        block("RESERVE", 60, 120)
    ])

    assert result.remaining_reserve_minutes == 60


def test_reserve_provenance():

    assert ledger().classify(
        study(60, 85)
    ) == "RESERVE"


def test_normal_provenance():

    assert ledger().classify(
        study(0, 25)
    ) == "NORMAL"


def test_cross_boundary_block_rejected():

    with pytest.raises(
        ValueError,
        match="capacity boundary"
    ):

        ledger().classify(
            study(50, 75)
        )


def test_overlapping_occupied_blocks_rejected():

    with pytest.raises(
        ValueError,
        match="Overlapping"
    ):

        calculate([

            study(60, 85),

            study(75, 100)

        ])


def test_multiple_reserve_windows():

    capacity = ReserveCapacityLedger([

        interval(60, 90),

        interval(120, 150)

    ])

    result = capacity.calculate(

        [study(60, 85)],

        NOW

    )

    assert result.original_reserve_minutes == 60

    assert result.remaining_reserve_minutes == 35


def test_overlapping_reserve_not_double_counted():

    capacity = ReserveCapacityLedger([

        interval(60, 100),

        interval(80, 120)

    ])

    result = capacity.calculate(
        [],
        NOW
    )

    assert result.original_reserve_minutes == 60


def test_free_intervals_returned():

    result = calculate([
        study(80, 100)
    ])

    assert result.free_intervals == (

        interval(60, 80),

        interval(100, 120)

    )


def test_release_future_reserve_booking():

    before = calculate([
        study(60, 85)
    ])

    after = calculate([])

    assert before.remaining_reserve_minutes == 35

    assert after.remaining_reserve_minutes == 60


def test_elapsed_booking_not_released_as_free():

    before = calculate(

        [study(60, 85)],

        now=90

    )

    after = calculate(

        [],

        now=90

    )

    assert before.remaining_reserve_minutes == 30

    assert after.remaining_reserve_minutes == 30


def test_capacity_accounting_invariant():

    result = calculate(

        [study(90, 115)],

        now=80

    )

    assert (

        result.occupied_reserve_minutes

        + result.elapsed_unused_minutes

        + result.remaining_reserve_minutes

    ) == result.original_reserve_minutes


def test_repeated_calculation_does_not_reset_reserve():

    occupied = [

        study(60, 85),

        rest(85, 90)

    ]

    capacity = ledger()

    first = capacity.calculate(
        occupied,
        NOW
    )

    second = capacity.calculate(
        occupied,
        NOW
    )

    assert first == second

    assert second.remaining_reserve_minutes == 30


def test_original_inputs_unchanged():

    reserve = [interval(60, 120)]

    occupied = [study(60, 85)]

    capacity = ReserveCapacityLedger(reserve)

    capacity.calculate(
        occupied,
        NOW
    )

    assert reserve == [interval(60, 120)]

    assert occupied == [study(60, 85)]


def test_partial_minute_boundary_rejected():

    reserve = RecoveryInterval(

        NOW + timedelta(seconds=30),

        NOW + timedelta(minutes=60)

    )

    with pytest.raises(ValueError):

        ReserveCapacityLedger([reserve])


def test_current_time_rounded_forward():

    result = ledger().calculate(

        [],

        NOW + timedelta(minutes=70, seconds=30)

    )

    assert result.remaining_reserve_minutes == 49

    assert result.elapsed_unused_minutes == 11
