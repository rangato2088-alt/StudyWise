
from dataclasses import replace
from datetime import timedelta

import pytest

from test_advanced_scheduling_engine import NOW

from test_continuous_scheduling_engine import (
    make_corrected_engine
)

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.algorithms.continuous_schedule_validator import (
    ContinuousScheduleValidator
)


def block(kind, start, end, task_id=None):

    return ScheduledBlock(
        kind,
        NOW + timedelta(minutes=start),
        NOW + timedelta(minutes=end),
        task_id
    )


def validate(engine, result):

    return ContinuousScheduleValidator.validate(
        result,
        engine.foundation,
        engine.provider
    )


@pytest.mark.parametrize(
    "splitting_allowed",
    [True, False]
)
def test_valid_schedule(splitting_allowed):

    engine = make_corrected_engine([

        {
            "id": 1,
            "minutes": 60,
            "split": splitting_allowed
        }

    ])

    assert validate(
        engine,
        engine.generate()
    )


@pytest.mark.parametrize(
    "splitting_allowed",
    [True, False]
)
def test_long_study_block_rejected(
    splitting_allowed
):

    engine = make_corrected_engine([

        {
            "id": 1,
            "minutes": 60,
            "split": splitting_allowed
        }

    ])

    invalid = replace(
        engine.generate(),
        blocks=(block("STUDY", 0, 60, 1),)
    )

    with pytest.raises(
        ValueError,
        match="preferred duration"
    ):

        validate(engine, invalid)


def test_missing_break_rejected():

    engine = make_corrected_engine([

        {"id": 1, "minutes": 50}

    ])

    invalid = replace(
        engine.generate(),

        blocks=(
            block("STUDY", 0, 25, 1),
            block("STUDY", 25, 50, 1)
        )
    )

    with pytest.raises(
        ValueError,
        match="break is missing"
    ):

        validate(engine, invalid)


def test_wrong_break_duration_rejected():

    engine = make_corrected_engine([

        {"id": 1, "minutes": 50}

    ])

    invalid = replace(
        engine.generate(),

        blocks=(
            block("STUDY", 0, 25, 1),
            block("BREAK", 25, 28),
            block("STUDY", 28, 53, 1)
        )
    )

    with pytest.raises(
        ValueError,
        match="break duration"
    ):

        validate(engine, invalid)


def test_unsplittable_partial_allocation():

    engine = make_corrected_engine([

        {
            "id": 1,
            "minutes": 60,
            "split": False
        }

    ])

    invalid = replace(
        engine.generate(),

        blocks=(block("STUDY", 0, 25, 1),)
    )

    with pytest.raises(
        ValueError,
        match="partially allocated"
    ):

        validate(engine, invalid)


def test_unsplittable_cross_window_rejected():

    engine = make_corrected_engine(

        [
            {
                "id": 1,
                "minutes": 50,
                "split": False
            }
        ],

        windows=[
            (0, 25),
            (60, 85)
        ]
    )

    invalid = replace(
        engine.generate(),

        blocks=(
            block("STUDY", 0, 25, 1),
            block("STUDY", 60, 85, 1)
        )
    )

    with pytest.raises(
        ValueError,
        match="crosses availability"
    ):

        validate(engine, invalid)


def test_allowed_fragmentation():

    engine = make_corrected_engine(

        [
            {
                "id": 1,
                "minutes": 30,
                "split": True
            }
        ],

        windows=[
            (0, 15),
            (60, 75)
        ]
    )

    assert validate(
        engine,
        engine.generate()
    )


def test_unsplittable_task_switching_rejected():

    engine = make_corrected_engine([

        {
            "id": 1,
            "minutes": 50,
            "split": False
        },

        {
            "id": 2,
            "minutes": 25
        }

    ])

    invalid = replace(
        engine.generate(),

        blocks=(
            block("STUDY", 0, 25, 1),
            block("BREAK", 25, 30),

            block("STUDY", 30, 55, 2),
            block("BREAK", 55, 60),

            block("STUDY", 60, 85, 1)
        )
    )

    with pytest.raises(
        ValueError,
        match="continuity violated"
    ):

        validate(engine, invalid)


def test_deadline_violation():

    engine = make_corrected_engine([

        {
            "id": 1,
            "minutes": 25,
            "deadline": NOW + timedelta(minutes=30)
        }

    ])

    invalid = replace(
        engine.generate(),

        blocks=(
            block("STUDY", 30, 55, 1),
        )
    )

    with pytest.raises(
        ValueError,
        match="deadline"
    ):

        validate(engine, invalid)


def test_dependency_violation():

    engine = make_corrected_engine(

        [
            {"id": 1, "minutes": 25},
            {"id": 2, "minutes": 25}
        ],

        dependencies=[(1, 2)]
    )

    invalid = replace(
        engine.generate(),

        blocks=(
            block("STUDY", 0, 25, 2),
        )
    )

    with pytest.raises(
        ValueError,
        match="prerequisites"
    ):

        validate(engine, invalid)


def test_reserve_violation():

    engine = make_corrected_engine(

        [{"id": 1, "minutes": 25}],

        windows=[(0, 100)],

        allocation=80
    )

    invalid = replace(
        engine.generate(),

        blocks=(
            block("STUDY", 80, 100, 1),
        )
    )

    with pytest.raises(
        ValueError,
        match="availability"
    ):

        validate(engine, invalid)


def test_workload_summary_mismatch():

    engine = make_corrected_engine([

        {"id": 1, "minutes": 25}

    ])

    invalid = replace(
        engine.generate(),
        total_focus_minutes=999
    )

    with pytest.raises(
        ValueError,
        match="Focus total"
    ):

        validate(engine, invalid)
