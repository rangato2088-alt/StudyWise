
from datetime import datetime, timedelta, timezone

import pytest

from app.services.capacity_service import (
    format_duration,
    normalize_utc,
    merge_intervals,
    get_remaining_intervals,
    calculate_available_minutes,
    calculate_capacity,
    build_capacity_summary
)


# ========================================
# TEST DATE HELPER
# ========================================

def dt(hour, minute=0):

    return datetime(
        2026, 12, 1,
        hour, minute,
        tzinfo=timezone.utc
    )


# ========================================
# DURATION FORMATTING TESTS
# ========================================

@pytest.mark.parametrize(
    "minutes, expected",
    [
        (0, "0h 00m"),
        (45, "0h 45m"),
        (60, "1h 00m"),
        (90, "1h 30m"),
        (2850, "47h 30m")
    ]
)
def test_format_duration(minutes, expected):

    assert format_duration(minutes) == expected


@pytest.mark.parametrize(
    "minutes",
    [-1, 2.5, "60", True]
)
def test_invalid_duration(minutes):

    with pytest.raises(ValueError):

        format_duration(minutes)


# ========================================
# TIMEZONE TESTS
# ========================================

def test_naive_utc_datetime():

    value = datetime(2026, 12, 1, 8, 0)

    assert normalize_utc(value) == dt(8)


def test_timezone_conversion():

    sri_lanka = timezone(
        timedelta(hours=5, minutes=30)
    )

    value = datetime(
        2026, 12, 1,
        13, 30,
        tzinfo=sri_lanka
    )

    assert normalize_utc(value) == dt(8)


def test_invalid_datetime():

    with pytest.raises(ValueError):

        normalize_utc("2026-12-01")


# ========================================
# OVERLAPPING AVAILABILITY TESTS
# ========================================

def test_empty_intervals():

    assert merge_intervals([]) == []


def test_separate_intervals():

    intervals = [
        (dt(8), dt(10)),
        (dt(12), dt(14))
    ]

    assert merge_intervals(intervals) == intervals


def test_overlapping_intervals():

    intervals = [
        (dt(8), dt(12)),
        (dt(10), dt(14))
    ]

    assert merge_intervals(intervals) == [
        (dt(8), dt(14))
    ]


def test_adjacent_intervals():

    intervals = [
        (dt(8), dt(10)),
        (dt(10), dt(12))
    ]

    assert merge_intervals(intervals) == [
        (dt(8), dt(12))
    ]


def test_nested_intervals():

    intervals = [
        (dt(8), dt(14)),
        (dt(10), dt(12))
    ]

    assert merge_intervals(intervals) == [
        (dt(8), dt(14))
    ]


def test_unsorted_intervals():

    intervals = [
        (dt(12), dt(14)),
        (dt(8), dt(10))
    ]

    assert merge_intervals(intervals) == [
        (dt(8), dt(10)),
        (dt(12), dt(14))
    ]


def test_duplicate_intervals():

    intervals = [
        (dt(8), dt(12)),
        (dt(8), dt(12))
    ]

    assert merge_intervals(intervals) == [
        (dt(8), dt(12))
    ]


@pytest.mark.parametrize(
    "start, end",
    [
        (dt(12), dt(8)),
        (dt(8), dt(8))
    ]
)
def test_invalid_interval(start, end):

    with pytest.raises(ValueError):

        merge_intervals([(start, end)])


# ========================================
# PAST TIME RESTRICTION TESTS
# ========================================

def test_remove_elapsed_interval():

    intervals = [
        (dt(8), dt(10))
    ]

    assert get_remaining_intervals(
        intervals,
        now=dt(11)
    ) == []


def test_partially_elapsed_interval():

    intervals = [
        (dt(8), dt(12))
    ]

    assert get_remaining_intervals(
        intervals,
        now=dt(10)
    ) == [
        (dt(10), dt(12))
    ]


def test_future_interval_preserved():

    intervals = [
        (dt(12), dt(14))
    ]

    assert get_remaining_intervals(
        intervals,
        now=dt(8)
    ) == intervals


# ========================================
# AVAILABLE MINUTES TESTS
# ========================================

def test_total_available_minutes():

    intervals = [
        (dt(8), dt(10)),
        (dt(12), dt(15, 30))
    ]

    assert calculate_available_minutes(
        intervals
    ) == 330


def test_no_double_counting():

    intervals = [
        (dt(8), dt(12)),
        (dt(10), dt(14))
    ]

    assert calculate_available_minutes(
        intervals
    ) == 360


def test_remaining_minutes():

    intervals = [
        (dt(8), dt(12)),
        (dt(14), dt(16))
    ]

    assert calculate_available_minutes(
        intervals,
        remaining_only=True,
        now=dt(10)
    ) == 240


def test_zero_available_minutes():

    assert calculate_available_minutes([]) == 0


# ========================================
# CAPACITY ALLOCATION TESTS
# ========================================

@pytest.mark.parametrize(
    "allocation, normal, reserve",
    [
        (70, 1260, 540),
        (80, 1440, 360),
        (90, 1620, 180),
        (100, 1800, 0)
    ]
)
def test_capacity_allocation(
    allocation,
    normal,
    reserve
):

    result = calculate_capacity(
        1800,
        allocation
    )

    assert result["normal_minutes"] == normal

    assert result["reserve_minutes"] == reserve

    assert result["normal_percent"] == allocation

    assert result["reserve_percent"] == (
        100 - allocation
    )

    assert normal + reserve == 1800


def test_capacity_rounding():

    result = calculate_capacity(101, 80)

    assert result["normal_minutes"] == 80

    assert result["reserve_minutes"] == 21


def test_zero_capacity():

    result = calculate_capacity(0, 80)

    assert result["normal_minutes"] == 0

    assert result["reserve_minutes"] == 0


@pytest.mark.parametrize(
    "allocation",
    [0, 75, 110, "80", True]
)
def test_invalid_allocation(allocation):

    with pytest.raises(ValueError):

        calculate_capacity(
            1800,
            allocation
        )


@pytest.mark.parametrize(
    "minutes",
    [-10, 60.5, "60", True]
)
def test_invalid_available_minutes(minutes):

    with pytest.raises(ValueError):

        calculate_capacity(
            minutes,
            80
        )


# ========================================
# COMPLETE CAPACITY SUMMARY
# ========================================

def test_capacity_summary():

    intervals = [
        (dt(8), dt(12)),
        (dt(14), dt(16))
    ]

    result = build_capacity_summary(
        intervals,
        80
    )

    assert result["total_minutes"] == 360

    assert result["total_display"] == "6h 00m"

    assert result["normal_display"] == "4h 48m"

    assert result["reserve_display"] == "1h 12m"


def test_remaining_capacity_summary():

    intervals = [
        (dt(8), dt(12)),
        (dt(14), dt(16))
    ]

    result = build_capacity_summary(
        intervals,
        80,
        remaining_only=True,
        now=dt(10)
    )

    assert result["total_display"] == "4h 00m"

    assert result["normal_display"] == "3h 12m"

    assert result["reserve_display"] == "0h 48m"
