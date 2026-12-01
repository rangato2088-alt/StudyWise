
from datetime import datetime, timedelta

import pytest

from app.algorithms.recovery_free_capacity import (
    RecoveryInterval,
    RecoveryFreeCapacity
)


NOW = datetime(2026, 12, 1, 8, 0)

Capacity = RecoveryFreeCapacity


def interval(start, end):

    return RecoveryInterval(

        NOW + timedelta(minutes=start),

        NOW + timedelta(minutes=end)

    )


def find(
    normal,
    occupied=(),
    reserve=(),
    now=0,
    deadline=None
):

    return Capacity.find_free_intervals(

        normal_windows=normal,

        occupied_blocks=occupied,

        reserve_windows=reserve,

        now=NOW + timedelta(minutes=now),

        deadline=(
            NOW + timedelta(minutes=deadline)
            if deadline is not None
            else None
        )

    )


def test_empty_availability():

    assert find([]) == []


def test_complete_free_window():

    assert find([
        interval(0, 60)
    ]) == [
        interval(0, 60)
    ]


def test_elapsed_window_excluded():

    assert find(
        [interval(0, 60)],
        now=60
    ) == []


def test_partially_elapsed_window():

    assert find(
        [interval(0, 60)],
        now=20
    ) == [
        interval(20, 60)
    ]


def test_existing_booking_excluded():

    assert find(

        [interval(0, 120)],

        occupied=[interval(30, 60)]

    ) == [

        interval(0, 30),

        interval(60, 120)

    ]


def test_reserve_excluded():

    assert find(

        [interval(0, 120)],

        reserve=[interval(90, 120)]

    ) == [

        interval(0, 90)

    ]


def test_fully_occupied_window():

    assert find(

        [interval(0, 60)],

        occupied=[interval(0, 60)]

    ) == []


def test_fully_reserved_window():

    assert find(

        [interval(0, 60)],

        reserve=[interval(0, 60)]

    ) == []


def test_booking_outside_availability():

    assert find(

        [interval(0, 60)],

        occupied=[interval(90, 120)]

    ) == [

        interval(0, 60)

    ]


def test_overlapping_bookings():

    assert find(

        [interval(0, 120)],

        occupied=[

            interval(20, 60),

            interval(40, 80)

        ]

    ) == [

        interval(0, 20),

        interval(80, 120)

    ]


def test_overlapping_available_windows():

    assert find([

        interval(0, 60),

        interval(30, 90)

    ]) == [

        interval(0, 90)

    ]


def test_adjacent_available_windows():

    assert find([

        interval(0, 30),

        interval(30, 60)

    ]) == [

        interval(0, 60)

    ]


def test_multiple_separate_windows():

    assert find([

        interval(0, 30),

        interval(60, 90)

    ]) == [

        interval(0, 30),

        interval(60, 90)

    ]


def test_deadline_truncates_window():

    assert find(

        [interval(0, 120)],

        deadline=75

    ) == [

        interval(0, 75)

    ]


def test_availability_after_deadline():

    assert find(

        [interval(60, 120)],

        deadline=30

    ) == []


def test_deadline_already_passed():

    assert find(

        [interval(0, 120)],

        now=60,

        deadline=30

    ) == []


def test_multiple_protected_intervals():

    assert find(

        [interval(0, 180)],

        occupied=[interval(90, 135)],

        reserve=[interval(135, 180)],

        now=60

    ) == [

        interval(60, 90)

    ]


def test_total_free_minutes():

    result = [

        interval(0, 25),

        interval(40, 75)

    ]

    assert Capacity.total_minutes(
        result
    ) == 60


def test_longest_continuous_interval():

    result = [

        interval(0, 25),

        interval(40, 90)

    ]

    assert Capacity.longest_interval_minutes(
        result
    ) == 50


def test_overlapping_capacity_not_double_counted():

    assert Capacity.total_minutes([

        interval(0, 60),

        interval(30, 90)

    ]) == 90


def test_empty_summary():

    assert Capacity.summarize([]) == {

        "interval_count": 0,

        "ordinary_free_minutes": 0,

        "longest_continuous_minutes": 0

    }


def test_capacity_summary():

    assert Capacity.summarize([

        interval(0, 25),

        interval(40, 90)

    ]) == {

        "interval_count": 2,

        "ordinary_free_minutes": 75,

        "longest_continuous_minutes": 50

    }


def test_invalid_interval():

    with pytest.raises(ValueError):

        interval(60, 30)


def test_original_inputs_unchanged():

    normal = [interval(0, 120)]

    occupied = [interval(20, 40)]

    reserve = [interval(90, 120)]

    originals = (

        normal.copy(),

        occupied.copy(),

        reserve.copy()

    )

    find(normal, occupied, reserve)

    assert (
        normal,
        occupied,
        reserve
    ) == originals


def test_current_time_rounded_forward():

    result = Capacity.find_free_intervals(

        [interval(0, 60)],

        [],

        [],

        NOW + timedelta(seconds=30)

    )

    assert result == [
        interval(1, 60)
    ]


def test_partial_minute_booking_protected():

    blocked = RecoveryInterval(

        NOW + timedelta(minutes=10, seconds=30),

        NOW + timedelta(minutes=20, seconds=30)

    )

    assert find(

        [interval(0, 60)],

        occupied=[blocked]

    ) == [

        interval(0, 10),

        interval(21, 60)

    ]


def test_deadline_rounded_backward():

    result = Capacity.find_free_intervals(

        [interval(0, 60)],

        [],

        [],

        NOW,

        NOW + timedelta(minutes=25, seconds=30)

    )

    assert result == [
        interval(0, 25)
    ]


def test_booking_covers_multiple_windows():

    assert find(

        [

            interval(0, 30),

            interval(60, 90)

        ],

        occupied=[interval(10, 80)]

    ) == [

        interval(0, 10),

        interval(80, 90)

    ]
