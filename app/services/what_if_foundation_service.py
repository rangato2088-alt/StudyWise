"""Build an independent scheduling foundation from a scenario snapshot."""
from dataclasses import dataclass
from collections.abc import Mapping
from app.algorithms.avl_tree import AVLTree
from app.algorithms.max_heap import MaxHeap
from app.algorithms.directed_graph import DirectedGraph
from app.algorithms.priority_calculator import PriorityCalculator
from app.services.what_if_snapshot_service import freeze

@dataclass(frozen=True)
class SimulationRecord:
    values: Mapping

    def __getattr__(self, name):
        try:
            return self.values[name]
        except KeyError:
            raise AttributeError(name) from None


def build_scenario_foundation(snapshot, focus_capacity_provider, *, apply_workload=True, apply_hypothetical=True):
    """Pure calculation; provider must describe the intended scenario capacity.

    Hypothetical tasks use simulation-only identifiers.
    """
    if not callable(focus_capacity_provider):
        raise ValueError("A focus capacity provider is required.")
    now = PriorityCalculator.normalize_datetime(snapshot.captured_at_utc)
    parents = {key: SimulationRecord(freeze(row)) for key, row in snapshot.parents.items()}
    units = {key: SimulationRecord(freeze(row)) for key, row in snapshot.units.items()}
    if apply_workload:
        seen = set()
        for adjustment in snapshot.adjustments["workload"]:
            task_id = adjustment["task_id"]
            minutes = adjustment["proposed_remaining_focus_minutes"]
            if task_id in seen:
                raise ValueError("Duplicate workload adjustment.")
            seen.add(task_id)
            if task_id not in units or units[task_id].progress_state == "COMPLETED":
                raise ValueError("Adjusted task is completed or unavailable.")
            if type(minutes) is not int or not 1 <= minutes <= 4294967295:
                raise ValueError("Invalid simulated workload.")
            units[task_id] = SimulationRecord(freeze({**units[task_id].values,
                                                    "remaining_focus_minutes": minutes}))
    hypothetical_task_ids = {}
    if apply_hypothetical:
        for row in snapshot.adjustments["hypothetical_tasks"]:
            source_id = row["hypothetical_task_id"]
            if type(source_id) is not int or not 1 <= source_id <= 2**64-1:
                raise ValueError("Invalid hypothetical task identifier.")
            # Outside the unsigned BIGINT database identifier domain.
            key = 2**64 + source_id
            if key in units or key in parents:
                raise ValueError("Duplicate hypothetical task identifier.")
            if row["scenario_id"] != snapshot.scenario_id:
                raise ValueError("Hypothetical task belongs to another scenario.")
            minutes = row["estimated_focus_minutes"]
            if type(minutes) is not int or not 1 <= minutes <= 4294967295:
                raise ValueError("Invalid hypothetical workload.")
            for rating in (row["importance"], row["difficulty"]):
                if type(rating) is not int or not 1 <= rating <= 5:
                    raise ValueError("Invalid hypothetical rating.")
            if row["splitting_allowed"] not in (0, 1):
                raise ValueError("Invalid hypothetical splitting preference.")
            parents[key] = SimulationRecord(freeze({
                "main_task_id": key, "user_id": snapshot.user_id,
                "title": row["title"], "subject_id": row["subject_id"],
                "task_type_id": row["task_type_id"],
                "other_task_type_name": row["other_task_type_name"],
                "task_kind": "STANDALONE", "notes": None,
                "deadline_at_utc": row["deadline_at_utc"],
                "importance": row["importance"], "created_at_utc": now,
                "updated_at_utc": now, "deleted_at_utc": None,
            }))
            units[key] = SimulationRecord(freeze({
                "task_id": key, "main_task_id": key, "unit_kind": "STANDALONE",
                "subtask_title": None, "task_type_id": None,
                "other_task_type_name": None, "remaining_focus_minutes": minutes,
                "difficulty": row["difficulty"],
                "splitting_allowed": bool(row["splitting_allowed"]),
                "progress_state": "NOT_STARTED", "completed_at_utc": None,
                "created_at_utc": now, "updated_at_utc": now,
            }))
            hypothetical_task_ids[key] = source_id
    for unit in units.values():
        if unit.main_task_id not in parents:
            raise ValueError("Missing academic parent.")
    completed_ids = {
        unit.task_id
        for unit in units.values()
        if unit.progress_state == "COMPLETED"
    }

    pending_ids = set(units) - completed_ids


    # ========================================
    # DIRECTED GRAPH
    # ========================================

    graph = DirectedGraph()
    for task_id in sorted(units):
        graph.add_task(task_id)
    for predecessor, successor in snapshot.dependencies:
        graph.add_dependency(predecessor, successor)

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

        "period_id": snapshot.period_id,

        "input_revision": snapshot.input_revision,

        "evaluated_at": now,

        "hypothetical_task_ids": freeze(hypothetical_task_ids),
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

