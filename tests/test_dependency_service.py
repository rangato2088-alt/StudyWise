
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import or_

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.main_task import MainTask
from app.models.executable_task import ExecutableTask
from app.models.task_dependency import TaskDependency
from app.models.planning_period import PlanningPeriod

from app.services.registration_service import register_user

from app.services.task_service import (
    create_main_task,
    get_executable_tasks,
    get_main_task,
    delete_main_task
)

from app.services.dependency_service import (
    create_dependency,
    delete_dependency,
    build_student_graph,
    get_student_dependencies,
    get_dependency_status,
    get_task_dependency_details
)

from app.services.planning_period_service import (
    create_planning_period,
    get_student_today
)


# ========================================
# TEST ENVIRONMENT
# ========================================

@pytest.fixture
def app():

    application = create_app()

    application.config["TESTING"] = True

    with application.app_context():

        yield application

        db.session.remove()


@pytest.fixture
def students(app):

    ids = []

    try:

        for _ in range(2):

            student = register_user(
                "Dependency Test Student",
                f"dependency_{uuid4().hex}@example.com",
                "StudyWise@Test2026!"
            )

            ids.append(student.user_id)

            student.email_verified_at_utc = (
                datetime.now(timezone.utc)
                .replace(tzinfo=None)
            )

            db.session.commit()

        yield ids

    finally:

        db.session.rollback()

        for user_id in ids:

            tasks = MainTask.query.filter_by(
                user_id=user_id
            ).all()

            parent_ids = [
                task.main_task_id
                for task in tasks
            ]

            if parent_ids:

                units = ExecutableTask.query.filter(
                    ExecutableTask.main_task_id.in_(
                        parent_ids
                    )
                ).all()

                unit_ids = [
                    unit.task_id
                    for unit in units
                ]

                if unit_ids:

                    TaskDependency.query.filter(
                        or_(
                            TaskDependency.predecessor_task_id.in_(
                                unit_ids
                            ),
                            TaskDependency.successor_task_id.in_(
                                unit_ids
                            )
                        )
                    ).delete(
                        synchronize_session=False
                    )

                    ExecutableTask.query.filter(
                        ExecutableTask.task_id.in_(unit_ids)
                    ).delete(
                        synchronize_session=False
                    )

                db.session.flush()

                for task in tasks:

                    db.session.delete(task)

            PlanningPeriod.query.filter_by(
                user_id=user_id
            ).delete(
                synchronize_session=False
            )

            db.session.flush()

            student = db.session.get(User, user_id)

            if student is not None:

                db.session.delete(student)

        db.session.commit()


# ========================================
# HELPER FUNCTIONS
# ========================================

def make_task(user_id, title):

    main_task = create_main_task(
        user_id=user_id,
        title=title,
        task_type_id=1,
        task_kind="STANDALONE",
        importance=4,
        remaining_focus_minutes=60,
        difficulty=3,
        splitting_allowed=True
    )

    unit = get_executable_tasks(
        user_id,
        main_task.main_task_id
    )[0]

    return main_task.main_task_id, unit.task_id


@pytest.fixture
def tasks(students):

    return [
        make_task(students[0], "Research"),
        make_task(students[0], "Implementation"),
        make_task(students[0], "Testing")
    ]


# ========================================
# CREATE AND RETRIEVE DEPENDENCIES
# ========================================

def test_create_dependency(students, tasks):

    first = tasks[0][1]
    second = tasks[1][1]

    result = create_dependency(
        students[0],
        first,
        second
    )

    assert result.predecessor_task_id == first

    assert result.successor_task_id == second

    assert len(
        get_student_dependencies(students[0])
    ) == 1


def test_dependency_persistence(students, tasks):

    first = tasks[0][1]
    second = tasks[1][1]

    create_dependency(
        students[0],
        first,
        second
    )

    db.session.remove()

    graph = build_student_graph(students[0])

    assert graph.has_dependency(first, second)

    assert graph.is_valid()


# ========================================
# DUPLICATE AND SELF DEPENDENCIES
# ========================================

def test_duplicate_dependency_rejected(
    students, tasks
):

    first = tasks[0][1]
    second = tasks[1][1]

    create_dependency(
        students[0],
        first,
        second
    )

    with pytest.raises(ValueError):

        create_dependency(
            students[0],
            first,
            second
        )

    assert len(
        get_student_dependencies(students[0])
    ) == 1


def test_self_dependency_rejected(students, tasks):

    first = tasks[0][1]

    with pytest.raises(ValueError):

        create_dependency(
            students[0],
            first,
            first
        )


# ========================================
# CIRCULAR DEPENDENCY PROTECTION
# ========================================

def test_circular_dependency_rejected(
    students, tasks
):

    first, second, third = [
        task[1] for task in tasks
    ]

    create_dependency(students[0], first, second)

    create_dependency(students[0], second, third)

    with pytest.raises(ValueError):

        create_dependency(
            students[0],
            third,
            first
        )

    graph = build_student_graph(students[0])

    assert graph.edge_count == 2

    assert not graph.has_cycle()


# ========================================
# TASK READINESS
# ========================================

def test_ready_and_blocked_tasks(students, tasks):

    first, second, third = [
        task[1] for task in tasks
    ]

    create_dependency(students[0], first, second)

    create_dependency(students[0], second, third)

    status = get_dependency_status(students[0])

    assert status["ready_task_ids"] == [first]

    assert set(status["blocked_task_ids"]) == {
        second, third
    }

    assert status["topological_order"] == [
        first, second, third
    ]


def test_missing_prerequisites(students, tasks):

    first = tasks[0][1]
    second = tasks[1][1]

    create_dependency(
        students[0],
        first,
        second
    )

    details = get_task_dependency_details(
        students[0],
        second
    )

    assert details["is_blocked"]

    assert details["missing_prerequisites"] == [
        first
    ]


# ========================================
# OWNERSHIP PROTECTION
# ========================================

def test_cross_student_dependency_rejected(
    students, tasks
):

    first = tasks[0][1]

    _, foreign_unit = make_task(
        students[1],
        "Private Task"
    )

    with pytest.raises(ValueError):

        create_dependency(
            students[0],
            first,
            foreign_unit
        )


def test_other_student_cannot_remove_dependency(
    students, tasks
):

    first = tasks[0][1]
    second = tasks[1][1]

    create_dependency(
        students[0],
        first,
        second
    )

    with pytest.raises(ValueError):

        delete_dependency(
            students[1],
            first,
            second
        )

    assert len(
        get_student_dependencies(students[0])
    ) == 1


# ========================================
# DELETION PROTECTION
# ========================================

def test_prerequisite_deletion_rejected(
    students, tasks
):

    parent_id, first = tasks[0]

    second = tasks[1][1]

    create_dependency(
        students[0],
        first,
        second
    )

    with pytest.raises(ValueError):

        delete_main_task(
            students[0],
            parent_id
        )

    assert get_main_task(
        students[0],
        parent_id
    ) is not None


def test_remove_dependency_unblocks_task(
    students, tasks
):

    first = tasks[0][1]
    second = tasks[1][1]

    create_dependency(
        students[0],
        first,
        second
    )

    delete_dependency(
        students[0],
        first,
        second
    )

    status = get_dependency_status(students[0])

    assert second in status["ready_task_ids"]

    assert status["dependency_count"] == 0


def test_delete_task_after_removing_dependency(
    students, tasks
):

    parent_id, first = tasks[0]

    second = tasks[1][1]

    create_dependency(
        students[0],
        first,
        second
    )

    delete_dependency(
        students[0],
        first,
        second
    )

    delete_main_task(
        students[0],
        parent_id
    )

    assert get_main_task(
        students[0],
        parent_id
    ) is None

    graph = build_student_graph(students[0])

    assert not graph.contains(first)


# ========================================
# SCHEDULING REVISION
# ========================================

def test_dependency_updates_planning_revision(
    students, tasks
):

    period = create_planning_period(
        user_id=students[0],
        start_date=(
            get_student_today(students[0])
            + timedelta(days=7)
        ),
        length_kind="14_DAYS",
        allocation_percent=80
    )

    previous_revision = period.input_revision

    first = tasks[0][1]
    second = tasks[1][1]

    create_dependency(
        students[0],
        first,
        second
    )

    assert period.input_revision == (
        previous_revision + 1
    )

    delete_dependency(
        students[0],
        first,
        second
    )

    assert period.input_revision == (
        previous_revision + 2
    )


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_failed_dependency_creation_rolls_back(
    students, tasks, monkeypatch
):

    def simulated_failure(*args):

        db.session.flush()

        raise RuntimeError(
            "Simulated database failure."
        )

    monkeypatch.setattr(
        "app.services.dependency_service."
        "increment_planning_revisions",
        simulated_failure
    )

    first = tasks[0][1]
    second = tasks[1][1]

    with pytest.raises(RuntimeError):

        create_dependency(
            students[0],
            first,
            second
        )

    assert get_student_dependencies(
        students[0]
    ) == []
