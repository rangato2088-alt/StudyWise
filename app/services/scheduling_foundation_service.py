
from datetime import datetime, timezone

from app.algorithms.avl_tree import AVLTree
from app.algorithms.max_heap import MaxHeap
from app.algorithms.priority_calculator import PriorityCalculator

from app.services.task_service import get_main_tasks

from app.services.dependency_service import (
    get_student_units,
    build_student_graph
)

from app.services.planning_period_service import (
    get_planning_period
)


def build_scheduling_foundation(
    user_id,
    period_id,
    focus_capacity_provider,
    now=None
):

    if now is None:

        now = datetime.now(timezone.utc)

    now = PriorityCalculator.normalize_datetime(now)

    period = get_planning_period(
        user_id,
        period_id
    )

    if period is None:

        raise ValueError(
            "Planning period not found."
        )

    if period.period_status == "CLOSED":

        raise ValueError(
            "Closed planning periods cannot be scheduled."
        )

    if not callable(focus_capacity_provider):

        raise ValueError(
            "A focus capacity provider is required."
        )

    # ========================================
    # LOAD ACADEMIC DATA
    # ========================================

    parents = {
        task.main_task_id: task
        for task in get_main_tasks(user_id)
    }

    units = {
        unit.task_id: unit
        for unit in get_student_units(user_id)
    }

    completed_ids = {
        unit.task_id
        for unit in units.values()
        if unit.progress_state == "COMPLETED"
    }

    pending_ids = set(units) - completed_ids


    # ========================================
    # DIRECTED GRAPH
    # ========================================

    graph = build_student_graph(user_id)

    ready_ids = graph.get_ready_tasks(
        completed_ids
    )

    blocked_ids = graph.get_blocked_tasks(
        completed_ids
    )


    # ========================================
    # AVL DEADLINE INDEX
    # ========================================

    deadline_index = AVLTree()

    tasks_without_deadlines = []

    for task_id in sorted(pending_ids):

        unit = units[task_id]

        parent = parents[unit.main_task_id]

        deadline = parent.deadline_at_utc

        if deadline is None:

            tasks_without_deadlines.append(task_id)

        else:

            deadline_index.insert(
                deadline,
                task_id
            )


    # ========================================
    # SIX-FACTOR PRIORITY EVALUATION
    # ========================================

    evaluations = {}

    for task_id in sorted(pending_ids):

        unit = units[task_id]

        parent = parents[unit.main_task_id]

        unfinished_successors = [

            successor_id

            for successor_id
            in graph.get_all_dependents(task_id)

            if successor_id not in completed_ids

        ]

        focus_capacity = focus_capacity_provider(
            parent.deadline_at_utc
        )

        evaluations[task_id] = (
            PriorityCalculator.evaluate(

                importance=parent.importance,

                difficulty=unit.difficulty,

                remaining_focus_minutes=(
                    unit.remaining_focus_minutes
                ),

                usable_focus_minutes=focus_capacity,

                unfinished_successor_count=(
                    len(unfinished_successors)
                ),

                created_at=unit.created_at_utc,

                now=now,

                deadline=parent.deadline_at_utc

            )
        )


    # ========================================
    # MAX HEAP - ELIGIBLE TASKS ONLY
    # ========================================

    heap = MaxHeap([

        (
            task_id,
            evaluations[task_id].priority_score
        )

        for task_id in ready_ids

    ])


    # ========================================
    # RETURN SCHEDULING FOUNDATION
    # ========================================

    return {

        "period_id": period.period_id,

        "input_revision": period.input_revision,

        "evaluated_at": now,

        "parents": parents,

        "units": units,

        "graph": graph,

        "deadline_index": deadline_index,

        "priority_heap": heap,

        "priority_evaluations": evaluations,

        "completed_task_ids": sorted(completed_ids),

        "pending_task_ids": sorted(pending_ids),

        "ready_task_ids": ready_ids,

        "blocked_task_ids": blocked_ids,

        "tasks_without_deadlines":
            tasks_without_deadlines,

        "overdue_task_ids": [

            task_id

            for _, task_id
            in deadline_index.overdue_tasks(now)

        ],

        "total_remaining_focus_minutes": sum(

            units[task_id].remaining_focus_minutes

            for task_id in pending_ids

        )
    }
