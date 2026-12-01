
import pytest

from app.algorithms.focus_capacity import (
    FocusCapacityCalculator,
    StudyPattern,
    StudyBlock
)


Calculator = FocusCapacityCalculator


@pytest.mark.parametrize(
    "style, focus, rest",
    [
        ("25_5", 25, 5),
        ("35_10", 35, 10),
        ("50_10", 50, 10)
    ]
)
def test_study_patterns(style, focus, rest):

    pattern = Calculator.get_pattern(style)

    assert pattern.focus_minutes == focus

    assert pattern.break_minutes == rest

    assert not pattern.provisional


def test_unsure_trial():

    pattern = Calculator.get_pattern(
        "UNSURE", True
    )

    assert pattern.focus_minutes == 25

    assert pattern.break_minutes == 5

    assert pattern.provisional


def test_unsure_without_trial():

    assert Calculator.get_pattern(
        "UNSURE"
    ) is None


def test_invalid_style():

    with pytest.raises(ValueError):

        Calculator.get_pattern("INVALID")


@pytest.mark.parametrize(
    "available, focus, rest, unused",
    [
        (0, 0, 0, 0),
        (10, 10, 0, 0),
        (25, 25, 0, 0),
        (26, 25, 0, 1),
        (30, 25, 0, 5),
        (31, 26, 5, 0),
        (55, 50, 5, 0),
        (60, 50, 5, 5),
        (120, 100, 15, 5)
    ]
)
def test_focus_capacity(
    available,
    focus,
    rest,
    unused
):

    result = Calculator.calculate(

        available,

        StudyPattern(25, 5)

    )

    assert result.focus_minutes == focus

    assert result.break_minutes == rest

    assert result.unused_minutes == unused


def test_35_minute_style():

    result = Calculator.calculate(
        90,
        StudyPattern(35, 10)
    )

    assert result.focus_minutes == 70

    assert result.break_minutes == 10

    assert result.unused_minutes == 10


def test_50_minute_style():

    result = Calculator.calculate(
        120,
        StudyPattern(50, 10)
    )

    assert result.focus_minutes == 100

    assert result.break_minutes == 10


def test_focus_limit():

    result = Calculator.calculate(

        120,

        StudyPattern(25, 5),

        focus_limit=40

    )

    assert result.focus_minutes == 40

    assert result.break_minutes == 5

    assert result.unused_minutes == 75


def test_zero_focus_limit():

    result = Calculator.calculate(

        120,

        StudyPattern(25, 5),

        focus_limit=0

    )

    assert result.focus_minutes == 0

    assert result.break_minutes == 0

    assert result.unused_minutes == 120


def test_study_block_generation():

    blocks = Calculator.build_blocks(
        65,
        StudyPattern(25, 5)
    )

    assert blocks == [

        StudyBlock("STUDY", 25),

        StudyBlock("BREAK", 5),

        StudyBlock("STUDY", 25),

        StudyBlock("BREAK", 5),

        StudyBlock("STUDY", 5)

    ]


def test_no_trailing_break():

    blocks = Calculator.build_blocks(
        60,
        StudyPattern(25, 5)
    )

    assert blocks[-1].kind == "STUDY"


def test_separate_intervals():

    result = Calculator.calculate_intervals(

        [30, 30, 30],

        StudyPattern(25, 5)

    )

    assert result.focus_minutes == 75

    assert result.break_minutes == 0

    assert result.unused_minutes == 15


def test_shared_focus_limit():

    result = Calculator.calculate_intervals(

        [60, 60],

        StudyPattern(25, 5),

        focus_limit=70

    )

    assert result.focus_minutes == 70

    assert result.break_minutes == 5

    assert result.unused_minutes == 45


def test_unsplittable_task_fits():

    assert Calculator.can_fit_unsplittable(
        90,
        120,
        StudyPattern(25, 5)
    )


def test_unsplittable_task_does_not_fit():

    assert not Calculator.can_fit_unsplittable(
        120,
        90,
        StudyPattern(25, 5)
    )


@pytest.mark.parametrize(
    "minutes",
    [-1, 1.5, True, "60"]
)
def test_invalid_minutes(minutes):

    with pytest.raises(ValueError):

        Calculator.calculate(
            minutes,
            StudyPattern(25, 5)
        )


@pytest.mark.parametrize(
    "pattern",
    [
        StudyPattern(0, 5),
        StudyPattern(-25, 5),
        StudyPattern(25, -5)
    ]
)
def test_invalid_pattern(pattern):

    with pytest.raises(ValueError):

        Calculator.calculate(
            120,
            pattern
        )


def test_capacity_conservation():

    for minutes in range(500):

        result = Calculator.calculate(
            minutes,
            StudyPattern(25, 5)
        )

        assert (

            result.focus_minutes

            + result.break_minutes

            + result.unused_minutes

        ) == minutes


def test_blocks_match_capacity():

    for minutes in range(200):

        pattern = StudyPattern(35, 10)

        result = Calculator.calculate(
            minutes,
            pattern
        )

        blocks = Calculator.build_blocks(
            minutes,
            pattern
        )

        focus = sum(

            block.minutes

            for block in blocks

            if block.kind == "STUDY"

        )

        rests = sum(

            block.minutes

            for block in blocks

            if block.kind == "BREAK"

        )

        assert focus == result.focus_minutes

        assert rests == result.break_minutes
