
from datetime import datetime, timedelta, timezone

import pytest

from app.algorithms.priority_calculator import (
    PriorityCalculator
)


NOW = datetime(2026, 12, 1, 8, 0)


@pytest.mark.parametrize(
    "hours, expected",
    [
        (-24, 5),
        (0, 5),
        (24, 5),
        (25, 4),
        (72, 4),
        (73, 3),
        (168, 3),
        (169, 2)
    ]
)
def test_urgency(hours, expected):

    deadline = NOW + timedelta(hours=hours)

    assert PriorityCalculator.calculate_urgency(
        deadline,
        NOW
    ) == expected


def test_no_deadline():

    assert PriorityCalculator.calculate_urgency(
        None,
        NOW
    ) == 1


@pytest.mark.parametrize(
    "remaining, capacity, expected",
    [
        (25, 100, 1),
        (26, 100, 2),
        (50, 100, 2),
        (51, 100, 3),
        (75, 100, 3),
        (76, 100, 4),
        (100, 100, 4),
        (101, 100, 5),
        (60, 0, 5)
    ]
)
def test_workload(remaining, capacity, expected):

    assert PriorityCalculator.calculate_workload(
        remaining,
        capacity
    ) == expected


@pytest.mark.parametrize(
    "count, expected",
    [(0, 0), (3, 3), (5, 5), (10, 5)]
)
def test_dependency(count, expected):

    assert PriorityCalculator.calculate_dependency(
        count
    ) == expected


@pytest.mark.parametrize(
    "hours, expected",
    [(0, 0), (23, 0), (24, 1), (120, 5), (240, 5)]
)
def test_waiting_age(hours, expected):

    created = NOW - timedelta(hours=hours)

    assert PriorityCalculator.calculate_waiting_age(
        created,
        NOW
    ) == expected


def test_maximum_priority():

    assert PriorityCalculator.calculate_score(
        5, 5, 5, 5, 5, 5
    ) == 100


def test_minimum_priority():

    assert PriorityCalculator.calculate_score(
        1, 1, 1, 0, 1, 0
    ) == 17


def test_complete_evaluation():

    result = PriorityCalculator.evaluate(
        importance=4,
        difficulty=4,
        remaining_focus_minutes=60,
        usable_focus_minutes=100,
        unfinished_successor_count=2,
        created_at=NOW - timedelta(days=2),
        now=NOW,
        deadline=NOW + timedelta(hours=12)
    )

    assert result.urgency_u == 5
    assert result.workload_w == 3
    assert result.dependency_b == 2
    assert result.waiting_age_a == 2
    assert result.priority_score == 79
    assert result.overdue_flag is False


def test_overdue_flag():

    result = PriorityCalculator.evaluate(
        importance=3,
        difficulty=3,
        remaining_focus_minutes=60,
        usable_focus_minutes=0,
        unfinished_successor_count=0,
        created_at=NOW - timedelta(days=2),
        now=NOW,
        deadline=NOW - timedelta(hours=1)
    )

    assert result.overdue_flag is True
    assert result.urgency_u == 5
    assert result.workload_w == 5


def test_timezone_normalization():

    aware = NOW.replace(tzinfo=timezone.utc)

    assert PriorityCalculator.normalize_datetime(
        aware
    ) == NOW


@pytest.mark.parametrize(
    "values",
    [
        (0, 3, 3, 0, 3, 0),
        (3, 6, 3, 0, 3, 0),
        (3, 3, 0, 0, 3, 0),
        (3, 3, 3, -1, 3, 0),
        (3, 3, 3, 0, 6, 0),
        (3, 3, 3, 0, 3, 6),
        (True, 3, 3, 0, 3, 0)
    ]
)
def test_invalid_scores(values):

    with pytest.raises(ValueError):

        PriorityCalculator.calculate_score(*values)


def test_future_creation_rejected():

    with pytest.raises(ValueError):

        PriorityCalculator.calculate_waiting_age(
            NOW + timedelta(days=1),
            NOW
        )


def test_negative_capacity_rejected():

    with pytest.raises(ValueError):

        PriorityCalculator.calculate_workload(
            60,
            -1
        )
