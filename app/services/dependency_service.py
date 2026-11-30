
from sqlalchemy import or_

from app.extensions import db

from app.models.main_task import MainTask
from app.models.executable_task import ExecutableTask
from app.models.task_dependency import TaskDependency

from app.algorithms.directed_graph import DirectedGraph

from app.services.planning_period_service import (
    lock_student
)

from app.services.task_service import (
    increment_planning_revisions
)


# ========================================
# GET STUDENT EXECUTABLE TASKS
# ========================================

def get_student_units(user_id, include_deleted=False):

    query = ExecutableTask.query.join(

        MainTask,

        ExecutableTask.main_task_id
        == MainTask.main_task_id

    ).filter(

        MainTask.user_id == user_id

    )

    if not include_deleted:

        query = query.filter(
            MainTask.deleted_at_utc.is_(None)
        )

    return query.order_by(
        ExecutableTask.task_id.asc()
    ).all()


# ========================================
# LOAD STORED DEPENDENCIES
# ========================================

def get_dependency_records(task_ids):

    task_ids = list(task_ids)

    if not task_ids:

        return []

    return TaskDependency.query.filter(

        or_(

            TaskDependency.predecessor_task_id.in_(
                task_ids
            ),

            TaskDependency.successor_task_id.in_(
                task_ids
            )

        )

    ).order_by(

        TaskDependency.predecessor_task_id,

        TaskDependency.successor_task_id

    ).all()


# ========================================
# BUILD CUSTOM DIRECTED GRAPH
# ========================================

def build_student_graph(user_id):

    graph = DirectedGraph()

    units = get_student_units(user_id)

    all_units = get_student_units(
        user_id,
        include_deleted=True
    )

    active_ids = {
        unit.task_id for unit in units
    }

    owned_ids = {
        unit.task_id for unit in all_units
    }

    for unit in units:

        graph.add_task(unit.task_id)

    records = get_dependency_records(
        owned_ids
    )

    for record in records:

        predecessor = record.predecessor_task_id

        successor = record.successor_task_id

        if (
            predecessor not in owned_ids
            or successor not in owned_ids
        ):

            raise ValueError(
                "Invalid cross-student dependency detected."
            )

        if (
            predecessor not in active_ids
            and successor in active_ids
        ):

            raise ValueError(
                "An active task depends on a deleted task. "
                "Remove the obsolete dependency first."
            )

        if (
            predecessor in active_ids
            and successor in active_ids
        ):

            graph.add_dependency(
                predecessor,
                successor
            )

    return graph


# ========================================
# VALIDATE DEPENDENCY OWNERSHIP
# ========================================

def validate_owned_units(
    user_id,
    predecessor_task_id,
    successor_task_id
):

    DirectedGraph.validate_task_id(
        predecessor_task_id
    )

    DirectedGraph.validate_task_id(
        successor_task_id
    )

    units = {

        unit.task_id: unit

        for unit in get_student_units(user_id)

    }

    predecessor = units.get(
        predecessor_task_id
    )

    successor = units.get(
        successor_task_id
    )

    if predecessor is None or successor is None:

        raise ValueError(
            "One or more academic tasks were not found."
        )

    return predecessor, successor


# ========================================
# CREATE DEPENDENCY
# ========================================

def create_dependency(
    user_id,
    predecessor_task_id,
    successor_task_id
):

    try:

        lock_student(user_id)

        predecessor, successor = (
            validate_owned_units(
                user_id,
                predecessor_task_id,
                successor_task_id
            )
        )

        if predecessor_task_id == successor_task_id:

            raise ValueError(
                "A task cannot depend on itself."
            )

        if successor.progress_state != "NOT_STARTED":

            raise ValueError(
                "Dependencies cannot be added "
                "to tasks that have already started."
            )

        graph = build_student_graph(
            user_id
        )

        added = graph.add_dependency(

            predecessor_task_id,

            successor_task_id

        )

        if not added:

            raise ValueError(
                "This dependency already exists."
            )

        dependency = TaskDependency(

            predecessor_task_id=predecessor_task_id,

            successor_task_id=successor_task_id

        )

        db.session.add(dependency)

        increment_planning_revisions(
            user_id
        )

        db.session.commit()

        return dependency

    except Exception:

        db.session.rollback()

        raise


# ========================================
# REMOVE DEPENDENCY
# ========================================

def delete_dependency(
    user_id,
    predecessor_task_id,
    successor_task_id
):

    try:

        lock_student(user_id)

        DirectedGraph.validate_task_id(
            predecessor_task_id
        )

        DirectedGraph.validate_task_id(
            successor_task_id
        )

        owned_ids = {

            unit.task_id

            for unit in get_student_units(
                user_id,
                include_deleted=True
            )

        }

        if (
            predecessor_task_id not in owned_ids
            or successor_task_id not in owned_ids
        ):

            raise ValueError(
                "Dependency not found."
            )

        dependency = db.session.get(

            TaskDependency,

            (
                predecessor_task_id,
                successor_task_id
            )

        )

        if dependency is None:

            raise ValueError(
                "Dependency not found."
            )

        db.session.delete(dependency)

        increment_planning_revisions(
            user_id
        )

        db.session.commit()

    except Exception:

        db.session.rollback()

        raise


# ========================================
# GET STUDENT DEPENDENCIES
# ========================================

def get_student_dependencies(user_id):

    owned_ids = {

        unit.task_id

        for unit in get_student_units(
            user_id,
            include_deleted=True
        )

    }

    records = get_dependency_records(
        owned_ids
    )

    return [

        record

        for record in records

        if (
            record.predecessor_task_id in owned_ids
            and record.successor_task_id in owned_ids
        )

    ]


# ========================================
# GET DEPENDENCY STATUS
# ========================================

def get_dependency_status(user_id):

    graph = build_student_graph(
        user_id
    )

    units = get_student_units(
        user_id
    )

    completed_ids = {

        unit.task_id

        for unit in units

        if unit.progress_state == "COMPLETED"

    }

    ready_ids = graph.get_ready_tasks(
        completed_ids
    )

    blocked_ids = graph.get_blocked_tasks(
        completed_ids
    )

    return {

        "graph": graph,

        "completed_task_ids": sorted(
            completed_ids
        ),

        "ready_task_ids": ready_ids,

        "blocked_task_ids": blocked_ids,

        "topological_order":
            graph.topological_sort(),

        "dependency_count":
            graph.edge_count,

        "task_count":
            len(graph)

    }


# ========================================
# GET INDIVIDUAL TASK DEPENDENCIES
# ========================================

def get_task_dependency_details(
    user_id,
    task_id
):

    status = get_dependency_status(
        user_id
    )

    graph = status["graph"]

    graph.require_task(task_id)

    return {

        "task_id": task_id,

        "prerequisites":
            graph.get_prerequisites(task_id),

        "dependents":
            graph.get_dependents(task_id),

        "all_prerequisites":
            graph.get_all_prerequisites(task_id),

        "all_dependents":
            graph.get_all_dependents(task_id),

        "missing_prerequisites":
            graph.get_missing_prerequisites(
                task_id,
                status["completed_task_ids"]
            ),

        "is_ready":
            task_id in status["ready_task_ids"],

        "is_blocked":
            task_id in status["blocked_task_ids"],

        "is_completed":
            task_id in status["completed_task_ids"]

    }
