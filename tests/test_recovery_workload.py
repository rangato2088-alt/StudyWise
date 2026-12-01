
import pytest

from app.algorithms.recovery_workload import (
    RecoveryWorkload
)


def test_no_retained_work():

    result = RecoveryWorkload.calculate(
        1, 120, 0
    )

    assert result.unallocated_minutes == 120


def test_partially_retained_work():

    result = RecoveryWorkload.calculate(
        1, 120, 75
    )

    assert result.unallocated_minutes == 45


def test_fully_allocated_task():

    result = RecoveryWorkload.calculate(
        1, 120, 120
    )

    assert result.unallocated_minutes == 0

    assert not result.requires_rearrangement


def test_excess_scheduled_work():

    result = RecoveryWorkload.calculate(
        1, 60, 90
    )

    assert result.excess_minutes == 30

    assert result.unallocated_minutes == 0

    assert result.requires_rearrangement


def test_completed_task():

    result = RecoveryWorkload.calculate(
        1, 0, 25
    )

    assert result.excess_minutes == 25

    assert result.requires_rearrangement


def test_unsplittable_partial_task():

    result = RecoveryWorkload.calculate(
        1, 120, 75, False
    )

    assert result.requires_rearrangement


def test_unsplittable_unallocated_task():

    result = RecoveryWorkload.calculate(
        1, 120, 0, False
    )

    assert result.unallocated_minutes == 120

    assert not result.requires_rearrangement


def test_splittable_partial_task():

    result = RecoveryWorkload.calculate(
        1, 120, 75, True
    )

    assert not result.requires_rearrangement


@pytest.mark.parametrize(
    "value",
    [-1, 1.5, True, None, "25"]
)
def test_invalid_remaining_minutes(value):

    with pytest.raises(ValueError):

        RecoveryWorkload.calculate(
            1, value, 0
        )


def test_invalid_retained_minutes():

    with pytest.raises(ValueError):

        RecoveryWorkload.calculate(
            1, 60, -5
        )


def test_multiple_tasks():

    tasks = [

        {
            "task_id": 1,
            "remaining_focus_minutes": 120,
            "splitting_allowed": True
        },

        {
            "task_id": 2,
            "remaining_focus_minutes": 60,
            "splitting_allowed": False
        }

    ]

    result = RecoveryWorkload.calculate_all(

        tasks,

        {1: 75}

    )

    assert result[0].unallocated_minutes == 45

    assert result[1].unallocated_minutes == 60


def test_duplicate_task_rejected():

    task = {

        "task_id": 1,

        "remaining_focus_minutes": 60,

        "splitting_allowed": True

    }

    with pytest.raises(ValueError):

        RecoveryWorkload.calculate_all(

            [task, task],

            {}

        )


def test_empty_task_list():

    assert RecoveryWorkload.calculate_all(
        [], {}
    ) == []
