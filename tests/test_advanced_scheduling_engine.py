
from dataclasses import replace

from datetime import datetime, timedelta

from types import SimpleNamespace

import pytest

from app.algorithms.directed_graph import DirectedGraph

from app.algorithms.focus_capacity import StudyPattern

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.algorithms.advanced_scheduling_engine import (
    AdvancedSchedulingEngine
)

from app.algorithms.schedule_validator import (
    ScheduleValidator
)

from app.services.focus_capacity_service import (
    DeadlineFocusCapacityProvider
)


NOW = datetime(2026, 12, 1, 8, 0)


def make_engine(
    tasks,
    dependencies=(),
    allocation=100
):

    graph = DirectedGraph()

    units = {}

    parents = {}

    for task in tasks:

        task_id = task["id"]

        graph.add_task(task_id)

        units[task_id] = SimpleNamespace(

            task_id=task_id,

            main_task_id=task_id,

            remaining_focus_minutes=task["minutes"],

            splitting_allowed=task.get("split", True),

            difficulty=task.get("difficulty", 3),

            created_at_utc=task.get(

                "created",

                NOW - timedelta(days=2)

            )

        )

        parents[task_id] = SimpleNamespace(

            importance=task.get("importance", 3),

            deadline_at_utc=task.get("deadline")

        )

    for predecessor, successor in dependencies:

        graph.add_dependency(
            predecessor,
            successor
        )

    foundation = {

        "graph": graph,

        "units": units,

        "parents": parents,

        "priority_evaluations": {},

        "completed_task_ids": [],

        "pending_task_ids": list(units)

    }

    provider = DeadlineFocusCapacityProvider(

        intervals=[

            (
                NOW,
                NOW + timedelta(minutes=120)
            )

        ],

        allocation_percent=allocation,

        pattern=StudyPattern(25, 5),

        now=NOW

    )

    return AdvancedSchedulingEngine(

        foundation,

        provider

    )


def test_dynamic_schedule_generation():

    engine = make_engine([

        {"id": 1, "minutes": 60}

    ])

    result = engine.generate()

    assert result.total_focus_minutes == 60

    assert result.remaining_minutes[1] == 0


def test_priority_recalculation():

    engine = make_engine([

        {"id": 1, "minutes": 60}

    ])

    engine.generate()

    history = engine.priority_history

    assert len(history) >= 2

    assert history[0]["remaining_minutes"] == 60

    assert any(

        record["remaining_minutes"] < 60

        for record in history

    )

    assert len({

        record["evaluated_at"]

        for record in history

    }) >= 2


def test_remaining_capacity_decreases():

    engine = make_engine([])

    before = engine.remaining_focus_capacity()

    engine.current_time += timedelta(minutes=30)

    after = engine.remaining_focus_capacity()

    assert after < before


def test_earliest_deadline_tie_break():

    engine = make_engine([

        {

            "id": 1,

            "minutes": 25,

            "deadline": NOW + timedelta(hours=12)

        },

        {

            "id": 2,

            "minutes": 25,

            "deadline": NOW + timedelta(hours=8)

        }

    ])

    result = engine.generate()

    assert result.blocks[0].task_id == 2


def test_oldest_creation_tie_break():

    engine = make_engine([

        {

            "id": 1,

            "minutes": 25,

            "created": NOW - timedelta(days=6)

        },

        {

            "id": 2,

            "minutes": 25,

            "created": NOW - timedelta(days=8)

        }

    ])

    result = engine.generate()

    assert result.blocks[0].task_id == 2


def test_task_id_tie_break():

    engine = make_engine([

        {"id": 5, "minutes": 25},

        {"id": 2, "minutes": 25}

    ])

    result = engine.generate()

    assert result.blocks[0].task_id == 2


def test_dependency_unlock():

    engine = make_engine(

        [

            {"id": 1, "minutes": 25},

            {

                "id": 2,

                "minutes": 25,

                "importance": 5

            }

        ],

        dependencies=[(1, 2)]

    )

    result = engine.generate()

    assert [

        block.task_id

        for block in result.blocks

        if block.kind == "STUDY"

    ] == [1, 2]


def test_reserve_preserved():

    engine = make_engine(

        [{"id": 1, "minutes": 200}],

        allocation=80

    )

    result = engine.generate()

    assert all(

        block.end <= engine.provider.normal_windows[0].end

        for block in result.blocks

    )


def test_repeated_generation():

    engine = make_engine([

        {"id": 1, "minutes": 60}

    ])

    assert engine.generate() == engine.generate()


def test_validator_accepts_valid_schedule():

    engine = make_engine([

        {"id": 1, "minutes": 25}

    ])

    result = engine.generate()

    assert ScheduleValidator.validate(

        result,

        engine.foundation,

        engine.provider

    )


def test_validator_rejects_overlap():

    engine = make_engine([

        {"id": 1, "minutes": 60}

    ])

    result = engine.generate()

    invalid = replace(

        result,

        blocks=(

            result.blocks[0],

            result.blocks[0]

        )

    )

    with pytest.raises(ValueError, match="Overlapping"):

        ScheduleValidator.validate(

            invalid,

            engine.foundation,

            engine.provider

        )


def test_validator_rejects_reserve_usage():

    engine = make_engine(

        [{"id": 1, "minutes": 25}],

        allocation=80

    )

    result = engine.generate()

    reserve = engine.provider.reserve_windows[0]

    invalid = replace(

        result,

        blocks=(

            ScheduledBlock(

                "STUDY",

                reserve.start,

                reserve.start + timedelta(minutes=10),

                1

            ),

        )

    )

    with pytest.raises(ValueError, match="availability"):

        ScheduleValidator.validate(

            invalid,

            engine.foundation,

            engine.provider

        )


def test_validator_rejects_unfinished_prerequisite():

    engine = make_engine(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)]

    )

    result = engine.generate()

    invalid = replace(

        result,

        blocks=(

            ScheduledBlock(

                "STUDY",

                NOW,

                NOW + timedelta(minutes=25),

                2

            ),

        )

    )

    with pytest.raises(ValueError, match="prerequisites"):

        ScheduleValidator.validate(

            invalid,

            engine.foundation,

            engine.provider

        )


def test_validator_rejects_split_unsplittable_task():

    engine = make_engine([

        {

            "id": 1,

            "minutes": 60,

            "split": False

        }

    ])

    result = engine.generate()

    invalid = replace(

        result,

        blocks=(

            ScheduledBlock(

                "STUDY",

                NOW,

                NOW + timedelta(minutes=25),

                1

            ),

        )

    )

    with pytest.raises(ValueError, match="Unsplittable"):

        ScheduleValidator.validate(

            invalid,

            engine.foundation,

            engine.provider

        )


def test_validator_rejects_deadline_violation():

    deadline = NOW + timedelta(minutes=30)

    engine = make_engine([

        {

            "id": 1,

            "minutes": 25,

            "deadline": deadline

        }

    ])

    result = engine.generate()

    invalid = replace(

        result,

        blocks=(

            ScheduledBlock(

                "STUDY",

                NOW + timedelta(minutes=30),

                NOW + timedelta(minutes=55),

                1

            ),

        )

    )

    with pytest.raises(ValueError, match="deadline"):

        ScheduleValidator.validate(

            invalid,

            engine.foundation,

            engine.provider

        )


def test_validator_rejects_incorrect_summary():

    engine = make_engine([

        {"id": 1, "minutes": 25}

    ])

    result = engine.generate()

    invalid = replace(

        result,

        total_focus_minutes=999

    )

    with pytest.raises(ValueError, match="Focus total"):

        ScheduleValidator.validate(

            invalid,

            engine.foundation,

            engine.provider

        )
