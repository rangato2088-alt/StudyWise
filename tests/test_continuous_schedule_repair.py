from datetime import timedelta

import pytest

from test_advanced_scheduling_engine import NOW

from test_continuous_scheduling_engine import (
    make_corrected_engine
)

from app.algorithms.focus_capacity import StudyPattern

from app.algorithms.scheduling_engine import ScheduledBlock

from app.algorithms.continuous_schedule_repair import (
    ContinuousScheduleRepair
)

from app.algorithms.continuous_deadline_risk_analyzer import (
    ContinuousDeadlineRiskAnalyzer
)


def make_repair(
    tasks,
    windows=None,
    pattern=None,
    locks=(),
    dependencies=(),
    allocation=100
):

    engine = make_corrected_engine(

        tasks,

        windows=windows,

        pattern=pattern,

        dependencies=dependencies,

        allocation=allocation

    )

    repair = ContinuousScheduleRepair(

        engine.foundation,

        engine.provider,

        locked_blocks=locks

    )

    return engine, repair


def get_risk(engine, result, task_id=1):

    analyzer = ContinuousDeadlineRiskAnalyzer(

        engine.foundation,

        engine.provider,

        result

    )

    return analyzer.analyze_task(task_id)


@pytest.mark.parametrize(
    "pattern, expected",
    [
        (StudyPattern(25, 5), [25, 25, 25, 25, 20]),
        (StudyPattern(35, 10), [35, 35, 35, 15]),
        (StudyPattern(50, 10), [50, 50, 20])
    ]
)
def test_repair_respects_all_study_styles(
    pattern,
    expected
):

    engine, repair = make_repair(

        [{"id": 1, "minutes": 120, "split": False}],

        pattern=pattern

    )

    result = repair.repair().schedule

    assert [

        block.minutes

        for block in result.blocks

        if block.kind == "STUDY"

    ] == expected


def test_risk_includes_break_capacity():

    engine, repair = make_repair(

        [{"id": 1, "minutes": 120, "split": False}],

        windows=[(0, 130)]

    )

    result = repair.repair().schedule

    risk = get_risk(engine, result)

    assert risk.warning_level == "AT_RISK"

    assert "140 minutes" in risk.reason

    assert "130 minutes" in risk.reason


def test_exact_fit_on_track():

    engine, repair = make_repair(

        [{"id": 1, "minutes": 120, "split": False}],

        windows=[(0, 140)]

    )

    result = repair.repair().schedule

    risk = get_risk(engine, result)

    assert risk.warning_level == "ON_TRACK"


def test_avoid_unnecessary_fragmentation():

    engine, repair = make_repair(

        [{"id": 1, "minutes": 30}],

        windows=[(0, 15), (60, 95)]

    )

    result = repair.repair().schedule

    assert result.blocks[0].start == (
        NOW + timedelta(minutes=60)
    )

    assert result.total_focus_minutes == 30


def test_necessary_fragmentation():

    engine, repair = make_repair(

        [{"id": 1, "minutes": 30}],

        windows=[(0, 15), (60, 75)]

    )

    result = repair.repair().schedule

    assert result.total_focus_minutes == 30

    assert [

        block.minutes

        for block in result.blocks

        if block.kind == "STUDY"

    ] == [15, 15]


def test_unsplittable_work_not_fragmented():

    engine, repair = make_repair(

        [{"id": 1, "minutes": 30, "split": False}],

        windows=[(0, 15), (60, 75)]

    )

    result = repair.repair().schedule

    assert result.total_focus_minutes == 0

    assert result.remaining_minutes[1] == 30


def test_locked_session_preserved():

    lock = ScheduledBlock(

        "STUDY",

        NOW + timedelta(minutes=60),

        NOW + timedelta(minutes=85),

        1

    )

    engine, repair = make_repair(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 50}

        ],

        locks=[lock]

    )

    result = repair.repair().schedule

    assert lock in result.blocks


def test_dependency_order_preserved():

    engine, repair = make_repair(

        [

            {"id": 1, "minutes": 50},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)]

    )

    result = repair.repair().schedule

    assert [

        block.task_id

        for block in result.blocks

        if block.kind == "STUDY"

    ] == [1, 1, 2]


def test_reserve_capacity_protected():

    engine, repair = make_repair(

        [{"id": 1, "minutes": 200}],

        windows=[(0, 150)],

        allocation=80

    )

    result = repair.repair().schedule

    assert all(

        block.end <= engine.provider.normal_windows[0].end

        for block in result.blocks

    )


def test_overdue_risk_preserved():

    engine, repair = make_repair([

        {

            "id": 1,

            "minutes": 60,

            "split": False,

            "deadline": NOW - timedelta(hours=1)

        }

    ])

    result = repair.repair().schedule

    risk = get_risk(engine, result)

    assert risk.warning_level == "OVERDUE"


def test_all_three_strategies_used():

    engine, repair = make_repair([

        {"id": 1, "minutes": 60}

    ])

    result = repair.repair()

    assert len(result.attempts) == 3

    assert all(

        attempt["valid"]

        for attempt in result.attempts

    )


def test_repeatable_schedule():

    engine, repair = make_repair([

        {"id": 1, "minutes": 60}

    ])

    assert repair.repair() == repair.repair()