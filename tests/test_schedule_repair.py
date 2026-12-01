
from datetime import timedelta

import pytest

from test_locked_scheduling_engine import (
    make_locked_engine,
    locked_study
)

from test_advanced_scheduling_engine import NOW

from app.algorithms.schedule_repair import (
    ScheduleRepair
)

from app.algorithms.deadline_risk_analyzer import (
    DeadlineRiskAnalyzer
)


def make_repair(
    tasks,
    locks=(),
    dependencies=(),
    allocation=100,
    max_attempts=3
):

    engine = make_locked_engine(

        tasks,

        locks,

        dependencies,

        allocation

    )

    repair = ScheduleRepair(

        engine.foundation,

        engine.provider,

        locks,

        max_attempts

    )

    return engine, repair


def test_three_repair_attempts():

    engine, repair = make_repair([

        {"id": 1, "minutes": 60}

    ])

    result = repair.repair()

    assert len(result.attempts) == 3

    assert result.schedule.total_focus_minutes == 60


def test_bounded_attempts():

    engine, repair = make_repair(

        [{"id": 1, "minutes": 25}],

        max_attempts=1

    )

    assert len(
        repair.repair().attempts
    ) == 1


@pytest.mark.parametrize(
    "attempts",
    [0, -1, 4, True]
)
def test_invalid_attempt_limit(attempts):

    with pytest.raises(ValueError):

        make_repair(

            [],

            max_attempts=attempts

        )


def test_repair_preserves_locks():

    lock = locked_study(1, 30, 55)

    engine, repair = make_repair(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 100}

        ],

        locks=[lock]

    )

    result = repair.repair()

    assert lock in result.schedule.blocks


def test_repair_preserves_reserve():

    engine, repair = make_repair(

        [{"id": 1, "minutes": 200}],

        allocation=80

    )

    result = repair.repair()

    assert all(

        block.end <= engine.provider.normal_windows[0].end

        for block in result.schedule.blocks

    )


def test_repair_preserves_dependencies():

    engine, repair = make_repair(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)]

    )

    result = repair.repair()

    assert [

        block.task_id

        for block in result.schedule.blocks

        if block.kind == "STUDY"

    ] == [1, 2]


def test_repair_not_worse_than_baseline():

    engine, repair = make_repair([

        {"id": 1, "minutes": 100},

        {"id": 2, "minutes": 75},

        {"id": 3, "minutes": 25}

    ])

    baseline = engine.generate()

    repaired = repair.repair()

    assert repair.quality(
        repaired.schedule
    ) <= repair.quality(baseline)


def test_earliest_deadline_baseline_included():

    engine, repair = make_repair([

        {"id": 1, "minutes": 25}

    ])

    result = repair.repair()

    strategies = [

        attempt["strategy"]

        for attempt in result.attempts

    ]

    assert "EARLIEST_DEADLINE" in strategies


def test_workload_not_modified():

    engine, repair = make_repair([

        {"id": 1, "minutes": 60}

    ])

    repair.repair()

    assert engine.units[1].remaining_focus_minutes == 60


def test_repeated_repair():

    engine, repair = make_repair([

        {"id": 1, "minutes": 60}

    ])

    assert repair.repair() == repair.repair()


# ========================================
# DEADLINE RISK TESTS
# ========================================

def analyze(tasks, dependencies=()):

    engine, repair = make_repair(

        tasks,

        dependencies=dependencies

    )

    schedule = repair.repair().schedule

    analyzer = DeadlineRiskAnalyzer(

        engine.foundation,

        engine.provider,

        schedule

    )

    return {

        item.task_id: item

        for item in analyzer.analyze()

    }


def test_on_track():

    risks = analyze([

        {

            "id": 1,

            "minutes": 25,

            "deadline": NOW + timedelta(hours=2)

        }

    ])

    assert risks[1].warning_level == "ON_TRACK"

    assert risks[1].shortfall_minutes == 0


def test_overdue():

    risks = analyze([

        {

            "id": 1,

            "minutes": 25,

            "deadline": NOW - timedelta(hours=1)

        }

    ])

    assert risks[1].warning_level == "OVERDUE"

    assert risks[1].shortfall_minutes == 25


def test_insufficient_time():

    risks = analyze([

        {

            "id": 1,

            "minutes": 150,

            "deadline": NOW + timedelta(hours=2)

        }

    ])

    assert risks[1].warning_level == "AT_RISK"

    assert risks[1].shortfall_minutes > 0


def test_continuous_slot_shortage():

    risks = analyze([

        {

            "id": 1,

            "minutes": 150,

            "split": False,

            "deadline": NOW + timedelta(hours=2)

        }

    ])

    assert risks[1].warning_level == "AT_RISK"

    assert "continuous" in risks[1].reason


def test_prerequisite_delay():

    risks = analyze(

        [

            {

                "id": 1,

                "minutes": 150

            },

            {

                "id": 2,

                "minutes": 25,

                "deadline": NOW + timedelta(hours=2)

            }

        ],

        dependencies=[(1, 2)]

    )

    assert risks[2].warning_level == "AT_RISK"

    assert "Prerequisite" in risks[2].reason


def test_unresolved_competing_work():

    risks = analyze([

        {

            "id": 1,

            "minutes": 100,

            "deadline": NOW + timedelta(hours=2)

        },

        {

            "id": 2,

            "minutes": 100,

            "deadline": NOW + timedelta(hours=2)

        }

    ])

    assert any(

        risk.warning_level == "UNRESOLVED"

        for risk in risks.values()

    )


def test_original_deadline_preserved():

    deadline = NOW + timedelta(hours=1)

    risks = analyze([

        {

            "id": 1,

            "minutes": 150,

            "deadline": deadline

        }

    ])

    assert risks[1].deadline == deadline
