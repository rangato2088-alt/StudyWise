
import pytest

from app.algorithms.focus_capacity import (
    FocusCapacityCalculator,
    StudyPattern,
    StudyBlock
)


Calculator = FocusCapacityCalculator

PATTERN = StudyPattern(25, 5)


@pytest.mark.parametrize(
    "focus, required",
    [
        (0, 0),
        (15, 15),
        (25, 25),
        (26, 31),
        (30, 35),
        (50, 55),
        (75, 85),
        (100, 115),
        (120, 140)
    ]
)
def test_required_continuous_duration(
    focus,
    required
):

    assert Calculator.required_continuous_minutes(
        focus,
        PATTERN
    ) == required


def test_35_10_style():

    assert Calculator.required_continuous_minutes(
        120,
        StudyPattern(35, 10)
    ) == 150


def test_50_10_style():

    assert Calculator.required_continuous_minutes(
        120,
        StudyPattern(50, 10)
    ) == 140


def test_unsplittable_exact_fit():

    assert Calculator.can_fit_unsplittable(
        120,
        140,
        PATTERN
    )


def test_unsplittable_insufficient_break_time():

    assert not Calculator.can_fit_unsplittable(
        120,
        120,
        PATTERN
    )


def test_unsplittable_one_minute_short():

    assert not Calculator.can_fit_unsplittable(
        120,
        139,
        PATTERN
    )


def test_complete_unsplittable_task():

    blocks = Calculator.build_continuous_task(
        120,
        140,
        PATTERN
    )

    assert blocks == [

        StudyBlock("STUDY", 25),
        StudyBlock("BREAK", 5),

        StudyBlock("STUDY", 25),
        StudyBlock("BREAK", 5),

        StudyBlock("STUDY", 25),
        StudyBlock("BREAK", 5),

        StudyBlock("STUDY", 25),
        StudyBlock("BREAK", 5),

        StudyBlock("STUDY", 20)

    ]


def test_unsplittable_reject_partial_placement():

    assert Calculator.build_continuous_task(
        120,
        100,
        PATTERN
    ) is None


def test_short_task():

    assert Calculator.build_continuous_task(
        15,
        30,
        PATTERN
    ) == [

        StudyBlock("STUDY", 15)

    ]


def test_no_unnecessary_trailing_break():

    blocks = Calculator.build_continuous_task(
        50,
        60,
        PATTERN
    )

    assert blocks[-1].kind == "STUDY"


def test_fragmentation_required():

    assert Calculator.requires_fragmentation(
        30,
        [15, 15],
        PATTERN
    )


def test_fragmentation_not_required():

    assert not Calculator.requires_fragmentation(
        30,
        [15, 35, 15],
        PATTERN
    )


def test_empty_availability():

    assert Calculator.requires_fragmentation(
        30,
        [],
        PATTERN
    )


def test_zero_workload():

    assert not Calculator.requires_fragmentation(
        0,
        [],
        PATTERN
    )


def test_fragmented_focus_capacity():

    result = Calculator.calculate_intervals(
        [15, 15],
        PATTERN,
        focus_limit=30
    )

    assert result.focus_minutes == 30

    assert result.study_session_count == 2


def test_duration_consistency():

    for minutes in range(1, 501):

        required = (
            Calculator.required_continuous_minutes(
                minutes,
                PATTERN
            )
        )

        result = Calculator.calculate(
            required,
            PATTERN
        )

        assert result.focus_minutes == minutes

        assert result.unused_minutes == 0

        assert not Calculator.can_fit_unsplittable(
            minutes,
            required - 1,
            PATTERN
        )


def test_study_duration_never_exceeded():

    blocks = Calculator.build_continuous_task(
        500,
        600,
        PATTERN
    )

    assert all(

        block.minutes <= 25

        for block in blocks

        if block.kind == "STUDY"

    )


def test_invalid_focus_duration():

    with pytest.raises(ValueError):

        Calculator.required_continuous_minutes(
            -1,
            PATTERN
        )
