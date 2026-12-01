
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app import create_app
from app.extensions import db

from app.models.user import User
from app.models.subject import Subject
from app.models.main_task import MainTask
from app.models.executable_task import ExecutableTask
from app.models.planning_period import PlanningPeriod

from app.services.registration_service import register_user
from app.services.subject_service import create_subject

from app.services.planning_period_service import (
    create_planning_period,
    get_student_today
)

from app.services.task_service import (
    get_task_types,
    create_main_task,
    get_main_tasks,
    get_main_task,
    get_executable_tasks,
    get_executable_task,
    update_main_task,
    update_executable_task,
    add_subtask,
    delete_main_task,
    get_task_summary
)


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
                "Academic Task Test Student",
                f"task_{uuid4().hex}@example.com",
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

            for task in tasks:

                ExecutableTask.query.filter_by(
                    main_task_id=task.main_task_id
                ).delete(synchronize_session=False)

                db.session.delete(task)

            db.session.flush()

            Subject.query.filter_by(
                user_id=user_id
            ).delete(synchronize_session=False)

            PlanningPeriod.query.filter_by(
                user_id=user_id
            ).delete(synchronize_session=False)

            db.session.flush()

            student = db.session.get(User, user_id)

            if student is not None:

                db.session.delete(student)

        db.session.commit()


def standalone(user_id, **changes):

    values = {
        "user_id": user_id,
        "title": "Revise Data Structures",
        "task_type_id": 1,
        "task_kind": "STANDALONE",
        "importance": 4,
        "remaining_focus_minutes": 120,
        "difficulty": 3,
        "splitting_allowed": True
    }

    values.update(changes)

    return create_main_task(**values)


def group_task(user_id):

    return create_main_task(
        user_id=user_id,
        title="Complete PDSA Coursework",
        task_type_id=1,
        task_kind="GROUP",
        importance=5,
        subtasks=[
            {
                "subtask_title": "Research",
                "remaining_focus_minutes": 60,
                "difficulty": 2
            },
            {
                "subtask_title": "Implementation",
                "remaining_focus_minutes": 120,
                "difficulty": 4
            }
        ]
    )


@pytest.fixture
def task(students):

    return standalone(students[0])


# ========================================
# TASK CATEGORY TESTING
# ========================================

def test_eight_task_types(app):

    assert len(get_task_types()) == 8


def test_custom_task_category(students):

    task = standalone(
        students[0],
        task_type_id=8,
        other_task_type_name="Independent Learning"
    )

    assert task.task_type_id == 8

    assert task.other_task_type_name == (
        "Independent Learning"
    )


def test_missing_custom_category(students):

    with pytest.raises(ValueError):

        standalone(
            students[0],
            task_type_id=8
        )


# ========================================
# STANDALONE TASK TESTING
# ========================================

def test_create_standalone_task(students, task):

    assert task.task_kind == "STANDALONE"

    units = get_executable_tasks(
        students[0],
        task.main_task_id
    )

    assert len(units) == 1

    assert units[0].unit_kind == "STANDALONE"

    assert units[0].remaining_focus_minutes == 120


def test_standalone_workload(students, task):

    summary = get_task_summary(
        students[0],
        task.main_task_id
    )

    assert summary["total_remaining_focus_minutes"] == 120

    assert summary["progress_state"] == "NOT_STARTED"


def test_task_title_cleaning(students):

    task = standalone(
        students[0],
        title="  Data    Structures  "
    )

    assert task.title == "Data Structures"


def test_task_persistence(students, task):

    task_id = task.main_task_id

    db.session.expire_all()

    result = get_main_task(
        students[0],
        task_id
    )

    assert result.title == "Revise Data Structures"


# ========================================
# GROUP TASK TESTING
# ========================================

def test_create_group_task(students):

    task = group_task(students[0])

    units = get_executable_tasks(
        students[0],
        task.main_task_id
    )

    assert task.task_kind == "GROUP"

    assert len(units) == 2

    assert all(
        unit.unit_kind == "SUBTASK"
        for unit in units
    )


def test_group_workload(students):

    task = group_task(students[0])

    summary = get_task_summary(
        students[0],
        task.main_task_id
    )

    assert summary["total_remaining_focus_minutes"] == 180

    assert summary["unit_count"] == 2

    assert summary["pending_count"] == 2


def test_add_subtask(students):

    task = group_task(students[0])

    add_subtask(
        user_id=students[0],
        main_task_id=task.main_task_id,
        subtask_title="Documentation",
        remaining_focus_minutes=90,
        difficulty=3
    )

    summary = get_task_summary(
        students[0],
        task.main_task_id
    )

    assert summary["unit_count"] == 3

    assert summary["total_remaining_focus_minutes"] == 270


def test_group_requires_subtasks(students):

    with pytest.raises(ValueError):

        create_main_task(
            user_id=students[0],
            title="Empty Group",
            task_type_id=1,
            task_kind="GROUP",
            importance=3,
            subtasks=[]
        )


@pytest.mark.parametrize("state,minutes", [("NOT_STARTED", 120), ("IN_PROGRESS", 75), ("COMPLETED", 0)])
def test_standalone_accepts_subtasks_preserving_original(students, task, state, minutes):
    user_id = students[0]
    original = get_executable_tasks(user_id, task.main_task_id)[0]
    original_id = original.task_id
    original.progress_state = state
    original.remaining_focus_minutes = minutes
    original.completed_at_utc = datetime.now(timezone.utc).replace(tzinfo=None) if state == "COMPLETED" else None
    db.session.commit()
    completed_at = original.completed_at_utc
    added = add_subtask(user_id, task.main_task_id, "Additional work", 30, 3)
    summary = get_task_summary(user_id, task.main_task_id)
    assert summary["main_task"].task_kind == "GROUP"
    assert summary["unit_count"] == 2
    assert summary["total_remaining_focus_minutes"] == minutes + 30
    retained = get_executable_task(user_id, original_id)
    assert retained.unit_kind == "SUBTASK"
    assert retained.subtask_title == task.title
    assert retained.remaining_focus_minutes == minutes
    assert retained.progress_state == state
    assert retained.completed_at_utc == completed_at
    assert retained.difficulty == 3 and retained.splitting_allowed
    assert added.task_id != original_id
    assert added.unit_kind == "SUBTASK" and added.progress_state == "NOT_STARTED"
    add_subtask(user_id, task.main_task_id, "Second addition", 15, 2)
    assert get_task_summary(user_id, task.main_task_id)["unit_count"] == 3


def test_invalid_subtask_does_not_convert_standalone(students, task):
    with pytest.raises(ValueError):
        add_subtask(students[0], task.main_task_id, "Invalid work", 0, 3)
    summary = get_task_summary(students[0], task.main_task_id)
    assert summary["main_task"].task_kind == "STANDALONE"
    assert summary["unit_count"] == 1
    assert summary["total_remaining_focus_minutes"] == 120


def test_other_student_cannot_convert_standalone(students, task):
    with pytest.raises(ValueError):
        add_subtask(students[1], task.main_task_id, "Not mine", 30, 3)
    assert get_task_summary(students[0], task.main_task_id)["main_task"].task_kind == "STANDALONE"


# ========================================
# INPUT VALIDATION
# ========================================

@pytest.mark.parametrize(
    "changes",
    [
        {"title": ""},
        {"title": "A" * 241},
        {"importance": 0},
        {"importance": 6},
        {"difficulty": 0},
        {"difficulty": 6},
        {"remaining_focus_minutes": 0},
        {"remaining_focus_minutes": -30},
        {"remaining_focus_minutes": 1.5},
        {"splitting_allowed": "yes"},
        {"task_type_id": 99},
        {"task_kind": "INVALID"}
    ]
)
def test_invalid_task_inputs(students, changes):

    with pytest.raises(ValueError):

        standalone(students[0], **changes)

    assert get_main_tasks(students[0]) == []


# ========================================
# SUBJECT ASSOCIATION
# ========================================

def test_owned_subject_allowed(students):

    subject = create_subject(
        students[0],
        "Data Structures"
    )

    task = standalone(
        students[0],
        subject_id=subject.subject_id
    )

    assert task.subject_id == subject.subject_id


def test_other_students_subject_rejected(students):

    subject = create_subject(
        students[1],
        "Private Subject"
    )

    with pytest.raises(ValueError):

        standalone(
            students[0],
            subject_id=subject.subject_id
        )


# ========================================
# EDITING
# ========================================

def test_update_main_task(students, task):

    updated = update_main_task(
        user_id=students[0],
        main_task_id=task.main_task_id,
        title="Advanced Data Structures",
        task_type_id=1,
        importance=5
    )

    assert updated.title == "Advanced Data Structures"

    assert updated.importance == 5


def test_update_workload(students, task):

    unit = get_executable_tasks(
        students[0],
        task.main_task_id
    )[0]

    update_executable_task(
        user_id=students[0],
        main_task_id=task.main_task_id,
        task_id=unit.task_id,
        remaining_focus_minutes=180,
        difficulty=4,
        splitting_allowed=False
    )

    summary = get_task_summary(
        students[0],
        task.main_task_id
    )

    assert summary["total_remaining_focus_minutes"] == 180

    assert summary["units"][0].splitting_allowed is False


def test_update_subtask(students):

    task = group_task(students[0])

    unit = get_executable_tasks(
        students[0],
        task.main_task_id
    )[0]

    updated = update_executable_task(
        user_id=students[0],
        main_task_id=task.main_task_id,
        task_id=unit.task_id,
        subtask_title="Advanced Research",
        remaining_focus_minutes=90,
        difficulty=4
    )

    assert updated.subtask_title == "Advanced Research"

    assert updated.remaining_focus_minutes == 90


# ========================================
# DEADLINE TESTING
# ========================================

def test_deadline_persists(students):

    deadline = (
        datetime.now(timezone.utc)
        .replace(tzinfo=None, microsecond=0)
        + timedelta(days=7)
    )

    task = standalone(
        students[0],
        deadline_at_utc=deadline
    )

    assert task.deadline_at_utc == deadline


def test_optional_deadline(students, task):

    assert task.deadline_at_utc is None


# ========================================
# OWNERSHIP SECURITY
# ========================================

def test_other_student_cannot_view_task(students, task):

    assert get_main_task(
        students[1],
        task.main_task_id
    ) is None


def test_other_student_cannot_view_units(students, task):

    unit = get_executable_tasks(
        students[0],
        task.main_task_id
    )[0]

    assert get_executable_tasks(
        students[1],
        task.main_task_id
    ) == []

    assert get_executable_task(
        students[1],
        unit.task_id
    ) is None


def test_other_student_cannot_edit_task(students, task):

    with pytest.raises(ValueError):

        update_main_task(
            user_id=students[1],
            main_task_id=task.main_task_id,
            title="Unauthorised Change",
            task_type_id=1,
            importance=3
        )


def test_other_student_cannot_edit_unit(students, task):

    unit = get_executable_tasks(
        students[0],
        task.main_task_id
    )[0]

    with pytest.raises(ValueError):

        update_executable_task(
            user_id=students[1],
            main_task_id=task.main_task_id,
            task_id=unit.task_id,
            remaining_focus_minutes=90,
            difficulty=3
        )


def test_other_student_cannot_delete_task(students, task):

    with pytest.raises(ValueError):

        delete_main_task(
            students[1],
            task.main_task_id
        )


# ========================================
# SOFT DELETION
# ========================================

def test_soft_delete_preserves_records(students, task):

    task_id = task.main_task_id

    delete_main_task(
        students[0],
        task_id
    )

    assert get_main_task(
        students[0],
        task_id
    ) is None

    saved = db.session.get(
        MainTask,
        task_id
    )

    assert saved.deleted_at_utc is not None

    assert ExecutableTask.query.filter_by(
        main_task_id=task_id
    ).count() == 1


def test_deleted_task_units_hidden(students, task):

    delete_main_task(
        students[0],
        task.main_task_id
    )

    assert get_executable_tasks(
        students[0],
        task.main_task_id
    ) == []


# ========================================
# SCHEDULING REVISION
# ========================================

def test_task_creation_updates_revision(students):

    period = create_planning_period(
        user_id=students[0],
        start_date=(
            get_student_today(students[0])
            + timedelta(days=7)
        ),
        length_kind="14_DAYS",
        allocation_percent=80
    )

    previous = period.input_revision

    standalone(students[0])

    assert period.input_revision == previous + 1


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_failed_creation_rolls_back(
    students,
    monkeypatch
):

    def simulated_failure(*args, **kwargs):

        db.session.flush()

        raise RuntimeError(
            "Simulated scheduling update failure."
        )

    monkeypatch.setattr(
        "app.services.task_service.increment_planning_revisions",
        simulated_failure
    )

    with pytest.raises(RuntimeError):

        standalone(students[0])

    assert MainTask.query.filter_by(
        user_id=students[0]
    ).count() == 0
