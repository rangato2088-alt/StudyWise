from datetime import timedelta

import pytest

from test_advanced_scheduling_engine import (
    make_engine,
    NOW
)

from app.algorithms.focus_capacity import StudyPattern

from app.algorithms.continuous_scheduling_engine import (
    ContinuousSchedulingEngine
)

from app.services.focus_capacity_service import (
    DeadlineFocusCapacityProvider
)


def make_corrected_engine(
    tasks,
    windows=None,
    pattern=None,
    dependencies=(),
    allocation=100,
    strategy="DYNAMIC_PRIORITY"
):

    base = make_engine(
        tasks,
        dependencies=dependencies
    )

    if windows is None:

        windows = [(0, 180)]

    provider = DeadlineFocusCapacityProvider(

        intervals=[

            (
                NOW + timedelta(minutes=start),
                NOW + timedelta(minutes=end)
            )

            for start, end in windows

        ],

        allocation_percent=allocation,

        pattern=pattern or StudyPattern(25, 5),

        now=NOW

    )

    return ContinuousSchedulingEngine(
        base.foundation,
        provider,
        strategy
    )


def study_blocks(result):

    return [
        block
        for block in result.blocks
        if block.kind == "STUDY"
    ]


# ========================================
# CORRECT UNSPLITTABLE BEHAVIOUR
# ========================================

def test_unsplittable_120_minutes():

    result = make_corrected_engine([

        {
            "id": 1,
            "minutes": 120,
            "split": False
        }

    ]).generate()

    assert [
        block.minutes
        for block in study_blocks(result)
    ] == [25, 25, 25, 25, 20]

    assert result.total_focus_minutes == 120

    assert result.total_break_minutes == 20

    assert result.remaining_minutes[1] == 0


def test_unsplittable_exact_continuous_fit():

    result = make_corrected_engine(

        [{"id": 1, "minutes": 120, "split": False}],

        windows=[(0, 140)]

    ).generate()

    assert result.total_focus_minutes == 120


def test_unsplittable_missing_break_capacity():

    result = make_corrected_engine(

        [{"id": 1, "minutes": 120, "split": False}],

        windows=[(0, 139)]

    ).generate()

    assert result.total_focus_minutes == 0

    assert result.remaining_minutes[1] == 120


def test_unsplittable_cannot_cross_windows():

    result = make_corrected_engine(

        [{"id": 1, "minutes": 30, "split": False}],

        windows=[(0, 15), (60, 75)]

    ).generate()

    assert result.total_focus_minutes == 0


def test_unsplittable_waits_for_suitable_window():

    result = make_corrected_engine(

        [{"id": 1, "minutes": 50, "split": False}],

        windows=[(0, 30), (60, 115)]

    ).generate()

    assert result.total_focus_minutes == 50

    assert result.blocks[0].start == (
        NOW + timedelta(minutes=60)
    )


# ========================================
# CORRECT SPLITTABLE BEHAVIOUR
# ========================================

def test_splittable_prefers_continuity():

    result = make_corrected_engine([

        {"id": 1, "minutes": 50},

        {"id": 2, "minutes": 50}

    ]).generate()

    assert [
        block.task_id
        for block in study_blocks(result)
    ] == [1, 1, 2, 2]


def test_split_only_when_necessary():

    result = make_corrected_engine(

        [{"id": 1, "minutes": 30}],

        windows=[(0, 15), (60, 75)]

    ).generate()

    assert [
        block.minutes
        for block in study_blocks(result)
    ] == [15, 15]

    assert result.remaining_minutes[1] == 0


def test_split_across_different_days():

    result = make_corrected_engine(

        [{"id": 1, "minutes": 30}],

        windows=[(0, 15), (1440, 1455)]

    ).generate()

    blocks = study_blocks(result)

    assert len(blocks) == 2

    assert blocks[0].start.date() != (
        blocks[1].start.date()
    )

    assert result.total_focus_minutes == 30


def test_avoid_unnecessary_fragmentation():

    result = make_corrected_engine(

        [{"id": 1, "minutes": 30}],

        windows=[(0, 15), (60, 95)]

    ).generate()

    assert result.blocks[0].start == (
        NOW + timedelta(minutes=60)
    )

    assert [
        block.minutes
        for block in study_blocks(result)
    ] == [25, 5]


# ========================================
# ALL STUDY STYLES
# ========================================

@pytest.mark.parametrize(
    "pattern, expected_study, expected_breaks",
    [
        (StudyPattern(25, 5),
         [25, 25, 25, 25, 20], 20),

        (StudyPattern(35, 10),
         [35, 35, 35, 15], 30),

        (StudyPattern(50, 10),
         [50, 50, 20], 20)
    ]
)
def test_all_study_styles(
    pattern,
    expected_study,
    expected_breaks
):

    result = make_corrected_engine(

        [{"id": 1, "minutes": 120, "split": False}],

        pattern=pattern

    ).generate()

    assert [
        block.minutes
        for block in study_blocks(result)
    ] == expected_study

    assert result.total_break_minutes == (
        expected_breaks
    )


def test_short_final_study_block():

    result = make_corrected_engine([

        {"id": 1, "minutes": 30}

    ]).generate()

    assert [
        block.minutes
        for block in study_blocks(result)
    ] == [25, 5]

    assert result.total_break_minutes == 5


def test_no_trailing_break():

    result = make_corrected_engine([

        {"id": 1, "minutes": 25}

    ]).generate()

    assert len(result.blocks) == 1

    assert result.total_break_minutes == 0


# ========================================
# PRESERVE EXISTING CONSTRAINTS
# ========================================

def test_dependency_order_preserved():

    result = make_corrected_engine(

        [

            {"id": 1, "minutes": 50},

            {"id": 2, "minutes": 25,
             "importance": 5}

        ],

        dependencies=[(1, 2)]

    ).generate()

    assert [
        block.task_id
        for block in study_blocks(result)
    ] == [1, 1, 2]


def test_deadline_includes_break_time():

    result = make_corrected_engine([

        {
            "id": 1,
            "minutes": 50,
            "split": False,
            "deadline": NOW + timedelta(minutes=54)
        }

    ]).generate()

    assert result.total_focus_minutes == 0


def test_fragmentation_respects_deadline():

    deadline = NOW + timedelta(minutes=40)

    result = make_corrected_engine([

        {
            "id": 1,
            "minutes": 60,
            "deadline": deadline
        }

    ]).generate()

    assert result.total_focus_minutes == 35

    assert all(
        block.end <= deadline
        for block in result.blocks
    )


def test_reserve_capacity_protected():

    engine = make_corrected_engine(

        [{"id": 1, "minutes": 200}],

        windows=[(0, 120)],

        allocation=80

    )

    result = engine.generate()

    end = engine.provider.normal_windows[0].end

    assert all(
        block.end <= end
        for block in result.blocks
    )


def test_no_overlapping_blocks():

    result = make_corrected_engine([

        {"id": 1, "minutes": 60},

        {"id": 2, "minutes": 50}

    ]).generate()

    for first, second in zip(
        result.blocks,
        result.blocks[1:]
    ):

        assert first.end <= second.start


def test_workload_conservation():

    result = make_corrected_engine([

        {"id": 1, "minutes": 120},

        {"id": 2, "minutes": 90}

    ]).generate()

    assert (

        result.total_focus_minutes

        + result.total_unscheduled_minutes

    ) == 210


@pytest.mark.parametrize(
    "strategy",
    [
        "DYNAMIC_PRIORITY",
        "EARLIEST_DEADLINE",
        "SHORTEST_WORKLOAD"
    ]
)
def test_all_strategies_respect_study_style(
    strategy
):

    result = make_corrected_engine(

        [{"id": 1, "minutes": 60, "split": False}],

        strategy=strategy

    ).generate()

    assert [
        block.minutes
        for block in study_blocks(result)
    ] == [25, 25, 10]

    assert result.total_break_minutes == 10


def test_original_task_workload_unchanged():

    engine = make_corrected_engine([

        {"id": 1, "minutes": 60}

    ])

    engine.generate()

    assert engine.units[1].remaining_focus_minutes == 60


def test_repeated_generation():

    engine = make_corrected_engine([

        {"id": 1, "minutes": 60}

    ])

    assert engine.generate() == engine.generate()