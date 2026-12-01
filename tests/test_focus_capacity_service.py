
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.algorithms.focus_capacity import StudyPattern

from app.services.focus_capacity_service import (
    DeadlineFocusCapacityProvider,
    build_focus_capacity_provider
)


NOW = datetime(2026, 12, 1, 8, 0)

PATTERN = StudyPattern(25, 5)


def interval(start, end):

    return (

        NOW + timedelta(minutes=start),

        NOW + timedelta(minutes=end)

    )


def provider(intervals, allocation=80):

    return DeadlineFocusCapacityProvider(

        intervals=intervals,

        allocation_percent=allocation,

        pattern=PATTERN,

        now=NOW

    )


def test_empty_availability():

    result = provider([])

    assert result() == 0

    assert result.get_reserve_minutes() == 0


def test_normal_and_reserve_allocation():

    result = provider([interval(0, 150)])

    summary = result.get_summary()

    assert summary["normal_minutes"] == 120

    assert summary["reserve_minutes"] == 30

    assert summary["usable_focus_minutes"] == 100


def test_full_allocation():

    result = provider(

        [interval(0, 60)],

        100

    )

    assert result() == 50

    assert result.get_reserve_minutes() == 0


def test_overlapping_intervals_merged():

    result = provider([

        interval(0, 60),

        interval(30, 120)

    ])

    assert (

        result.get_summary()["total_available_minutes"]

        == 120

    )


def test_touching_intervals_merged():

    result = provider([

        interval(0, 30),

        interval(30, 60)

    ])

    assert len(result.intervals) == 1


def test_past_interval_excluded():

    result = provider([

        interval(-120, -60)

    ])

    assert result() == 0


def test_current_interval_clipped():

    result = provider([

        interval(-30, 30)

    ])

    assert (

        result.get_summary()["total_available_minutes"]

        == 30

    )


def test_capacity_before_deadline():

    result = provider(

        [interval(0, 120)],

        100

    )

    deadline = NOW + timedelta(minutes=60)

    assert result(deadline) == 50


def test_overdue_deadline():

    result = provider([interval(0, 120)])

    deadline = NOW - timedelta(hours=1)

    assert result(deadline) == 0


def test_deadline_equals_now():

    result = provider([interval(0, 120)])

    assert result(NOW) == 0


def test_availability_after_deadline_excluded():

    result = provider([

        interval(120, 240)

    ])

    deadline = NOW + timedelta(minutes=60)

    assert result(deadline) == 0


def test_separate_intervals():

    result = provider(

        [

            interval(0, 30),

            interval(60, 90)

        ],

        100

    )

    assert result() == 50

    assert len(result.normal_windows) == 2


def test_reserve_not_used_as_normal_focus():

    result = provider([interval(0, 100)])

    assert result() == 70

    assert result.get_reserve_minutes() == 20


def test_allocation_rounding():

    result = provider([

        interval(0, 11),

        interval(20, 31),

        interval(40, 51)

    ])

    summary = result.get_summary()

    assert summary["normal_minutes"] == 26

    assert summary["reserve_minutes"] == 7


def test_capacity_conservation():

    result = provider([

        interval(0, 120),

        interval(180, 300)

    ])

    summary = result.get_summary()

    assert (

        summary["usable_focus_minutes"]

        + summary["suggested_break_minutes"]

        + summary["unused_normal_minutes"]

        + summary["reserve_minutes"]

    ) == summary["total_available_minutes"]


def test_cached_capacity():

    result = provider([interval(0, 120)])

    assert result() == result()

    assert len(result._cache) == 1


def test_timezone_normalization():

    result = provider([interval(0, 120)])

    deadline = NOW.replace(

        tzinfo=timezone.utc

    ) + timedelta(minutes=60)

    assert result(deadline) == 50


@pytest.mark.parametrize(

    "allocation",

    [0, 75, 101, True]

)
def test_invalid_allocation(allocation):

    with pytest.raises(ValueError):

        provider(

            [interval(0, 120)],

            allocation

        )


def test_invalid_interval():

    with pytest.raises(ValueError):

        provider([interval(60, 30)])


def test_database_occurrence_adapter():

    occurrence = SimpleNamespace(

        start_at_utc=NOW,

        end_at_utc=NOW + timedelta(minutes=120)

    )

    result = build_focus_capacity_provider(

        occurrences=[occurrence],

        allocation_percent=100,

        study_style="25_5",

        now=NOW

    )

    assert result() == 100


def test_provisional_study_style():

    result = build_focus_capacity_provider(

        occurrences=[],

        allocation_percent=80,

        study_style="UNSURE",

        temporary_trial=True,

        now=NOW

    )

    assert result.pattern.provisional


def test_unsure_without_trial_rejected():

    with pytest.raises(ValueError):

        build_focus_capacity_provider(

            occurrences=[],

            allocation_percent=80,

            study_style="UNSURE",

            now=NOW

        )
