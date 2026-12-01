
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.algorithms.directed_graph import DirectedGraph

from app.algorithms.focus_capacity import StudyPattern

from app.algorithms.scheduling_engine import (
    SchedulingEngine
)

from app.services.focus_capacity_service import (
    DeadlineFocusCapacityProvider
)


NOW = datetime(2026, 12, 1, 8, 0)


def make_engine(
    tasks,
    intervals=None,
    dependencies=(),
    completed=(),
    allocation=100,
    pattern=None
):

    graph = DirectedGraph()

    units = {}

    parents = {}

    evaluations = {}

    for task in tasks:

        task_id = task["id"]

        graph.add_task(task_id)

        units[task_id] = SimpleNamespace(

            task_id=task_id,

            main_task_id=task_id,

            remaining_focus_minutes=task["minutes"],

            splitting_allowed=task.get(
                "split", True
            )

        )

        parents[task_id] = SimpleNamespace(

            deadline_at_utc=task.get(
                "deadline"
            )

        )

        evaluations[task_id] = SimpleNamespace(

            priority_score=task.get(
                "priority", 50
            )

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

        "priority_evaluations": evaluations,

        "completed_task_ids": list(completed),

        "pending_task_ids": [

            task_id

            for task_id in units

            if task_id not in completed

        ]

    }

    if intervals is None:

        intervals = [

            (
                NOW,
                NOW + timedelta(minutes=120)
            )

        ]

    provider = DeadlineFocusCapacityProvider(

        intervals=intervals,

        allocation_percent=allocation,

        pattern=pattern or StudyPattern(25, 5),

        now=NOW

    )

    return SchedulingEngine(
        foundation,
        provider
    )


def study_blocks(result):

    return [

        block

        for block in result.blocks

        if block.kind == "STUDY"

    ]


def test_empty_tasks():

    result = make_engine([]).generate()

    assert result.blocks == ()

    assert result.total_focus_minutes == 0


def test_single_task():

    result = make_engine([

        {"id": 1, "minutes": 25}

    ]).generate()

    assert result.total_focus_minutes == 25

    assert result.remaining_minutes[1] == 0

    assert result.planned_completed_ids == (1,)


def test_highest_priority_first():

    result = make_engine([

        {"id": 1, "minutes": 25, "priority": 50},

        {"id": 2, "minutes": 25, "priority": 90}

    ]).generate()

    assert study_blocks(result)[0].task_id == 2


def test_dependency_overrides_priority():

    result = make_engine(

        [

            {
                "id": 1,
                "minutes": 25,
                "priority": 50
            },

            {
                "id": 2,
                "minutes": 25,
                "priority": 100
            }

        ],

        dependencies=[(1, 2)]

    ).generate()

    assert [

        block.task_id

        for block in study_blocks(result)

    ] == [1, 2]


def test_multiple_prerequisites():

    result = make_engine(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25},

            {
                "id": 3,
                "minutes": 25,
                "priority": 100
            }

        ],

        dependencies=[

            (1, 3),

            (2, 3)

        ]

    ).generate()

    ids = [

        block.task_id

        for block in study_blocks(result)

    ]

    assert ids[-1] == 3


def test_completed_prerequisite():

    result = make_engine(

        [

            {"id": 1, "minutes": 25},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)],

        completed=[1]

    ).generate()

    assert study_blocks(result)[0].task_id == 2

    assert result.planned_completed_ids == (2,)


def test_splittable_task():

    result = make_engine([

        {"id": 1, "minutes": 60}

    ]).generate()

    assert [

        block.minutes

        for block in study_blocks(result)

    ] == [25, 25, 10]

    assert result.total_break_minutes == 10


def test_unsplittable_task():

    result = make_engine([

        {
            "id": 1,
            "minutes": 60,
            "split": False
        }

    ]).generate()

    assert len(study_blocks(result)) == 1

    assert study_blocks(result)[0].minutes == 60


def test_unsplittable_task_too_large():

    result = make_engine([

        {
            "id": 1,
            "minutes": 150,
            "split": False
        }

    ]).generate()

    assert result.total_focus_minutes == 0

    assert result.remaining_minutes[1] == 150


def test_skip_infeasible_high_priority_task():

    result = make_engine([

        {
            "id": 1,
            "minutes": 150,
            "split": False,
            "priority": 100
        },

        {
            "id": 2,
            "minutes": 25,
            "priority": 50
        }

    ]).generate()

    assert study_blocks(result)[0].task_id == 2


def test_respect_deadline():

    deadline = NOW + timedelta(minutes=40)

    result = make_engine([

        {
            "id": 1,
            "minutes": 60,
            "deadline": deadline
        }

    ]).generate()

    assert result.total_focus_minutes == 35

    assert result.remaining_minutes[1] == 25

    assert all(

        block.end <= deadline

        for block in study_blocks(result)

    )


def test_overdue_task_not_allocated():

    result = make_engine([

        {
            "id": 1,
            "minutes": 30,
            "deadline": NOW - timedelta(hours=1)
        }

    ]).generate()

    assert result.total_focus_minutes == 0

    assert result.remaining_minutes[1] == 30


def test_protected_reserve():

    engine = make_engine(

        [{"id": 1, "minutes": 200}],

        allocation=80

    )

    result = engine.generate()

    normal_end = engine.provider.normal_windows[0].end

    assert all(

        block.end <= normal_end

        for block in result.blocks

    )


def test_no_overlapping_blocks():

    result = make_engine([

        {"id": 1, "minutes": 100}

    ]).generate()

    for first, second in zip(

        result.blocks,

        result.blocks[1:]

    ):

        assert first.end <= second.start


def test_insufficient_capacity():

    result = make_engine([

        {"id": 1, "minutes": 150}

    ]).generate()

    assert result.total_focus_minutes == 100

    assert result.total_unscheduled_minutes == 50


def test_no_availability():

    result = make_engine(

        [{"id": 1, "minutes": 60}],

        intervals=[]

    ).generate()

    assert result.blocks == ()

    assert result.remaining_minutes[1] == 60


def test_blocked_task_not_scheduled_early():

    result = make_engine(

        [

            {"id": 1, "minutes": 150},

            {"id": 2, "minutes": 25}

        ],

        dependencies=[(1, 2)]

    ).generate()

    assert all(

        block.task_id == 1

        for block in study_blocks(result)

    )

    assert result.remaining_minutes[2] == 25


def test_no_trailing_break():

    result = make_engine([

        {"id": 1, "minutes": 25}

    ]).generate()

    assert result.blocks[-1].kind == "STUDY"

    assert result.total_break_minutes == 0


def test_separate_availability_windows():

    result = make_engine(

        [{"id": 1, "minutes": 50}],

        intervals=[

            (
                NOW,
                NOW + timedelta(minutes=25)
            ),

            (
                NOW + timedelta(minutes=60),
                NOW + timedelta(minutes=85)
            )

        ]

    ).generate()

    assert result.total_focus_minutes == 50

    assert result.total_break_minutes == 0


def test_original_workload_not_modified():

    engine = make_engine([

        {"id": 1, "minutes": 60}

    ])

    result = engine.generate()

    assert result.remaining_minutes[1] == 0

    assert engine.units[1].remaining_focus_minutes == 60


def test_repeated_generation_is_consistent():

    engine = make_engine([

        {"id": 1, "minutes": 60}

    ])

    assert engine.generate() == engine.generate()


def test_workload_conservation():

    result = make_engine([

        {"id": 1, "minutes": 75},

        {"id": 2, "minutes": 75}

    ]).generate()

    assert (

        result.total_focus_minutes

        + result.total_unscheduled_minutes

    ) == 150
