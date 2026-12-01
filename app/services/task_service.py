
from datetime import datetime, timezone

from sqlalchemy import select

from app.extensions import db

from app.models.subject import Subject
from app.models.academic_task_type import AcademicTaskType
from app.models.main_task import MainTask
from app.models.executable_task import ExecutableTask
from app.models.planning_period import PlanningPeriod

from app.services.planning_period_service import lock_student


# ========================================
# GENERAL VALIDATION
# ========================================

def utc_now():

    return datetime.now(timezone.utc).replace(
        tzinfo=None
    )


def validate_text(value, field_name, max_length):

    if not isinstance(value, str):

        raise ValueError(
            f"{field_name} must be text."
        )

    value = " ".join(value.split())

    if not value:

        raise ValueError(
            f"{field_name} is required."
        )

    if len(value) > max_length:

        raise ValueError(
            f"{field_name} cannot exceed "
            f"{max_length} characters."
        )

    return value


def validate_rating(value, field_name):

    if type(value) is not int or not 1 <= value <= 5:

        raise ValueError(
            f"{field_name} must be between 1 and 5."
        )

    return value


def validate_focus_minutes(minutes):

    if (
        type(minutes) is not int
        or not 1 <= minutes <= 4294967295
    ):

        raise ValueError(
            "Remaining focus minutes must be "
            "a positive whole number within the supported range."
        )

    return minutes


def validate_splitting_allowed(value):

    if type(value) is not bool:

        raise ValueError(
            "Invalid splitting preference."
        )

    return value


def validate_notes(notes):

    if notes is None:

        return None

    if not isinstance(notes, str):

        raise ValueError(
            "Notes must be text."
        )

    notes = notes.strip()

    if len(notes.encode("utf-8")) > 65535:

        raise ValueError(
            "Task notes are too long."
        )

    return notes or None


def validate_deadline(deadline):

    if deadline is None:

        return None

    if not isinstance(deadline, datetime):

        raise ValueError(
            "Invalid task deadline."
        )

    if deadline.utcoffset() is not None:

        deadline = deadline.astimezone(
            timezone.utc
        ).replace(tzinfo=None)

    # Naive datetime values must already represent UTC.

    return deadline.replace(
        microsecond=(
            deadline.microsecond // 1000
        ) * 1000
    )


# ========================================
# TASK TYPE MANAGEMENT
# ========================================

def get_task_types():

    return AcademicTaskType.query.filter_by(
        is_enabled=True
    ).order_by(
        AcademicTaskType.sort_order.asc()
    ).all()


def validate_task_type(
    task_type_id,
    other_task_type_name=None,
    allow_inherit=False
):

    if task_type_id is None and allow_inherit:

        if other_task_type_name not in (None, ""):

            raise ValueError(
                "An inherited task type cannot "
                "have a custom category."
            )

        return None, None

    if (
        type(task_type_id) is not int
        or not 1 <= task_type_id <= 8
    ):

        raise ValueError(
            "Invalid academic task type."
        )

    task_type = AcademicTaskType.query.filter_by(
        task_type_id=task_type_id,
        is_enabled=True
    ).first()

    if task_type is None:

        raise ValueError(
            "This academic task type is unavailable."
        )

    if task_type_id == 8:

        other_task_type_name = validate_text(
            other_task_type_name,
            "Custom task type",
            120
        )

    else:

        if other_task_type_name not in (None, ""):

            raise ValueError(
                "Custom categories require "
                "the Other task type."
            )

        other_task_type_name = None

    return task_type_id, other_task_type_name


# ========================================
# SUBJECT OWNERSHIP
# ========================================

def validate_subject(user_id, subject_id):

    if subject_id is None:

        return None

    if type(subject_id) is not int:

        raise ValueError(
            "Invalid subject."
        )

    subject = Subject.query.filter_by(
        user_id=user_id,
        subject_id=subject_id
    ).first()

    if subject is None:

        raise ValueError(
            "Subject not found."
        )

    return subject_id


# ========================================
# SCHEDULING REVISION
# ========================================

def increment_planning_revisions(user_id):

    periods = db.session.execute(

        select(PlanningPeriod)

        .where(
            PlanningPeriod.user_id == user_id,
            PlanningPeriod.period_status.in_(
                ["DRAFT", "ACTIVE"]
            )
        )

        .order_by(PlanningPeriod.period_id)

        .with_for_update()

        .execution_options(
            populate_existing=True
        )

    ).scalars().all()

    for period in periods:

        period.input_revision += 1


# ========================================
# RETRIEVE MAIN TASKS
# ========================================

def get_main_tasks(user_id):

    return MainTask.query.filter(

        MainTask.user_id == user_id,

        MainTask.deleted_at_utc.is_(None)

    ).order_by(

        MainTask.deadline_at_utc.is_(None),

        MainTask.deadline_at_utc.asc(),

        MainTask.main_task_id.asc()

    ).all()


def get_main_task(user_id, main_task_id):

    return MainTask.query.filter(

        MainTask.user_id == user_id,

        MainTask.main_task_id == main_task_id,

        MainTask.deleted_at_utc.is_(None)

    ).first()


def lock_main_task(user_id, main_task_id):

    task = db.session.execute(

        select(MainTask)

        .where(
            MainTask.user_id == user_id,

            MainTask.main_task_id == main_task_id,

            MainTask.deleted_at_utc.is_(None)
        )

        .with_for_update()

        .execution_options(
            populate_existing=True
        )

    ).scalar_one_or_none()

    if task is None:

        raise ValueError(
            "Academic task not found."
        )

    return task


# ========================================
# RETRIEVE EXECUTABLE TASKS
# ========================================

def get_executable_tasks(user_id, main_task_id):

    return ExecutableTask.query.join(

        MainTask,

        ExecutableTask.main_task_id
        == MainTask.main_task_id

    ).filter(

        MainTask.user_id == user_id,

        MainTask.main_task_id == main_task_id,

        MainTask.deleted_at_utc.is_(None)

    ).order_by(

        ExecutableTask.task_id.asc()

    ).all()


def get_executable_task(user_id, task_id):

    return ExecutableTask.query.join(

        MainTask,

        ExecutableTask.main_task_id
        == MainTask.main_task_id

    ).filter(

        MainTask.user_id == user_id,

        ExecutableTask.task_id == task_id,

        MainTask.deleted_at_utc.is_(None)

    ).first()


def lock_executable_task(main_task_id, task_id):

    task = db.session.execute(

        select(ExecutableTask)

        .where(
            ExecutableTask.main_task_id
            == main_task_id,

            ExecutableTask.task_id == task_id
        )

        .with_for_update()

        .execution_options(
            populate_existing=True
        )

    ).scalar_one_or_none()

    if task is None:

        raise ValueError(
            "Executable task not found."
        )

    return task


# ========================================
# VALIDATE EXECUTABLE TASK INPUT
# ========================================

def prepare_unit_values(
    remaining_focus_minutes,
    difficulty,
    splitting_allowed
):

    return {

        "remaining_focus_minutes":
            validate_focus_minutes(
                remaining_focus_minutes
            ),

        "difficulty":
            validate_rating(
                difficulty,
                "Difficulty"
            ),

        "splitting_allowed":
            validate_splitting_allowed(
                splitting_allowed
            )
    }


# ========================================
# VALIDATE SUBTASK INPUT
# ========================================

def prepare_subtask_values(data):

    if not isinstance(data, dict):

        raise ValueError(
            "Invalid subtask information."
        )

    title = validate_text(
        data.get("subtask_title"),
        "Subtask title",
        240
    )

    task_type_id, custom_type = validate_task_type(

        data.get("task_type_id"),

        data.get("other_task_type_name"),

        allow_inherit=True

    )

    values = prepare_unit_values(

        data.get("remaining_focus_minutes"),

        data.get("difficulty"),

        data.get("splitting_allowed", True)

    )

    values.update({

        "subtask_title": title,

        "task_type_id": task_type_id,

        "other_task_type_name": custom_type

    })

    return values


# ========================================
# CREATE MAIN TASK AND EXECUTABLE UNITS
# ========================================

def create_main_task(
    user_id,
    title,
    task_type_id,
    task_kind,
    importance,
    subject_id=None,
    other_task_type_name=None,
    notes=None,
    deadline_at_utc=None,
    remaining_focus_minutes=None,
    difficulty=None,
    splitting_allowed=True,
    subtasks=None
):

    try:

        lock_student(user_id)

        title = validate_text(
            title,
            "Task title",
            240
        )

        importance = validate_rating(
            importance,
            "Importance"
        )

        subject_id = validate_subject(
            user_id,
            subject_id
        )

        task_type_id, custom_type = (
            validate_task_type(
                task_type_id,
                other_task_type_name
            )
        )

        notes = validate_notes(notes)

        deadline = validate_deadline(
            deadline_at_utc
        )

        if task_kind == "STANDALONE":

            if subtasks:

                raise ValueError(
                    "Standalone tasks cannot "
                    "contain subtasks."
                )

            unit = prepare_unit_values(
                remaining_focus_minutes,
                difficulty,
                splitting_allowed
            )

            unit["unit_kind"] = "STANDALONE"

            units = [unit]

        elif task_kind == "GROUP":

            if (
                remaining_focus_minutes is not None
                or difficulty is not None
            ):

                raise ValueError(
                    "Group task estimates belong "
                    "to individual subtasks."
                )

            if not isinstance(subtasks, list) or not subtasks:

                raise ValueError(
                    "Group tasks require at least "
                    "one subtask."
                )

            units = []

            for data in subtasks:

                unit = prepare_subtask_values(data)

                unit["unit_kind"] = "SUBTASK"

                units.append(unit)

        else:

            raise ValueError(
                "Invalid task structure."
            )

        main_task = MainTask(

            user_id=user_id,

            title=title,

            subject_id=subject_id,

            task_type_id=task_type_id,

            other_task_type_name=custom_type,

            task_kind=task_kind,

            importance=importance,

            notes=notes,

            deadline_at_utc=deadline

        )

        db.session.add(main_task)

        db.session.flush()

        for values in units:

            executable = ExecutableTask(

                main_task_id=main_task.main_task_id,

                progress_state="NOT_STARTED",

                **values

            )

            db.session.add(executable)

        increment_planning_revisions(user_id)

        db.session.commit()

        return main_task

    except Exception:

        db.session.rollback()

        raise


# ========================================
# UPDATE MAIN TASK INFORMATION
# ========================================

def update_main_task(
    user_id,
    main_task_id,
    title,
    task_type_id,
    importance,
    subject_id=None,
    other_task_type_name=None,
    notes=None,
    deadline_at_utc=None
):

    try:

        lock_student(user_id)

        task = lock_main_task(
            user_id,
            main_task_id
        )

        task_type_id, custom_type = (
            validate_task_type(
                task_type_id,
                other_task_type_name
            )
        )

        values = {

            "title": validate_text(
                title,
                "Task title",
                240
            ),

            "task_type_id": task_type_id,

            "other_task_type_name": custom_type,

            "importance": validate_rating(
                importance,
                "Importance"
            ),

            "subject_id": validate_subject(
                user_id,
                subject_id
            ),

            "notes": validate_notes(notes),

            "deadline_at_utc": validate_deadline(
                deadline_at_utc
            )

        }

        changed = any(

            getattr(task, field) != value

            for field, value in values.items()

        )

        if changed:

            for field, value in values.items():

                setattr(task, field, value)

            increment_planning_revisions(user_id)

        db.session.commit()

        return task

    except Exception:

        db.session.rollback()

        raise


# ========================================
# ADD SUBTASK TO ANY EXISTING ACADEMIC TASK
# ========================================

def add_subtask(
    user_id,
    main_task_id,
    subtask_title,
    remaining_focus_minutes,
    difficulty,
    splitting_allowed=True,
    task_type_id=None,
    other_task_type_name=None
):

    try:

        lock_student(user_id)

        parent = lock_main_task(
            user_id,
            main_task_id
        )

        values = prepare_subtask_values({

            "subtask_title": subtask_title,

            "remaining_focus_minutes":
                remaining_focus_minutes,

            "difficulty": difficulty,

            "splitting_allowed": splitting_allowed,

            "task_type_id": task_type_id,

            "other_task_type_name":
                other_task_type_name

        })

        # Preserve the original executable ID and all recorded work. The
        # student lock serializes this conversion with scheduling and progress.
        if parent.task_kind == "STANDALONE":
            units = get_executable_tasks(user_id, main_task_id)
            if len(units) != 1:
                raise ValueError("Standalone task must have exactly one study unit.")
            original = lock_executable_task(main_task_id, units[0].task_id)
            if original.unit_kind != "STANDALONE":
                raise ValueError("Invalid standalone task structure.")
            original.unit_kind = "SUBTASK"
            original.subtask_title = parent.title
            parent.task_kind = "GROUP"
        elif parent.task_kind != "GROUP":
            raise ValueError("Invalid task structure.")

        subtask = ExecutableTask(

            main_task_id=main_task_id,

            unit_kind="SUBTASK",

            progress_state="NOT_STARTED",

            **values

        )

        db.session.add(subtask)

        increment_planning_revisions(user_id)

        db.session.commit()

        return subtask

    except Exception:

        db.session.rollback()

        raise


# ========================================
# UPDATE EXECUTABLE TASK
# ========================================

def update_executable_task(
    user_id,
    main_task_id,
    task_id,
    remaining_focus_minutes,
    difficulty,
    splitting_allowed=True,
    subtask_title=None,
    task_type_id=None,
    other_task_type_name=None
):

    try:

        lock_student(user_id)

        parent = lock_main_task(
            user_id,
            main_task_id
        )

        task = lock_executable_task(
            parent.main_task_id,
            task_id
        )

        if task.progress_state == "COMPLETED":

            raise ValueError(
                "Completed tasks cannot currently "
                "be edited."
            )

        values = prepare_unit_values(

            remaining_focus_minutes,

            difficulty,

            splitting_allowed

        )

        if task.unit_kind == "SUBTASK":

            values = prepare_subtask_values({

                "subtask_title": subtask_title,

                "remaining_focus_minutes":
                    remaining_focus_minutes,

                "difficulty": difficulty,

                "splitting_allowed":
                    splitting_allowed,

                "task_type_id": task_type_id,

                "other_task_type_name":
                    other_task_type_name

            })

        elif (
            subtask_title is not None
            or task_type_id is not None
            or other_task_type_name is not None
        ):

            raise ValueError(
                "Standalone tasks inherit their "
                "title and category from the main task."
            )

        changed = any(

            getattr(task, field) != value

            for field, value in values.items()

        )

        if changed:

            for field, value in values.items():

                setattr(task, field, value)

            increment_planning_revisions(user_id)

        db.session.commit()

        return task

    except Exception:

        db.session.rollback()

        raise


# ========================================
# SOFT DELETE MAIN TASK
# ========================================

def delete_main_task(user_id, main_task_id):

    try:

        lock_student(user_id)

        task = lock_main_task(
            user_id,
            main_task_id
        )

        ensure_task_can_be_deleted(
            user_id,
            main_task_id
        )

        task.deleted_at_utc = utc_now()

        increment_planning_revisions(user_id)

        db.session.commit()

    except Exception:

        db.session.rollback()

        raise


# ========================================
# TASK SUMMARY
# ========================================

def get_task_summary(user_id, main_task_id):

    main_task = get_main_task(
        user_id,
        main_task_id
    )

    if main_task is None:

        raise ValueError(
            "Academic task not found."
        )

    units = get_executable_tasks(
        user_id,
        main_task_id
    )

    total_minutes = sum(

        unit.remaining_focus_minutes

        for unit in units

    )

    completed_count = sum(

        unit.progress_state == "COMPLETED"

        for unit in units

    )

    if units and completed_count == len(units):

        status = "COMPLETED"

    elif any(

        unit.progress_state != "NOT_STARTED"

        for unit in units

    ):

        status = "IN_PROGRESS"

    else:

        status = "NOT_STARTED"

    return {

        "main_task": main_task,

        "units": units,

        "total_remaining_focus_minutes":
            total_minutes,

        "unit_count": len(units),

        "completed_count": completed_count,

        "pending_count":
            len(units) - completed_count,

        "progress_state": status

    }


# ========================================
# DEPENDENCY DELETION PROTECTION
# ========================================

def ensure_task_can_be_deleted(user_id, main_task_id):

    from sqlalchemy import or_

    from app.models.task_dependency import TaskDependency

    unit_ids = {
        unit.task_id
        for unit in get_executable_tasks(
            user_id,
            main_task_id
        )
    }

    if not unit_ids:
        return

    records = TaskDependency.query.filter(
        or_(
            TaskDependency.predecessor_task_id.in_(unit_ids),
            TaskDependency.successor_task_id.in_(unit_ids)
        )
    ).all()

    for record in records:

        if record.predecessor_task_id in unit_ids:

            other_id = record.successor_task_id

        else:

            other_id = record.predecessor_task_id

        if other_id in unit_ids:
            continue

        other_parent = MainTask.query.join(
            ExecutableTask,
            ExecutableTask.main_task_id
            == MainTask.main_task_id
        ).filter(
            ExecutableTask.task_id == other_id
        ).first()

        if other_parent is None:

            raise ValueError(
                "Invalid task dependency detected."
            )

        if other_parent.user_id != user_id:

            raise ValueError(
                "Invalid cross-student dependency detected."
            )

        if (
            record.predecessor_task_id in unit_ids
            and other_parent.deleted_at_utc is None
        ):

            raise ValueError(
                "This task cannot be deleted because "
                "another academic task depends on it. "
                "Remove the dependency first."
            )
