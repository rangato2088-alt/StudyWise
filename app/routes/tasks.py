
from datetime import datetime, timezone

from flask import (
    Blueprint, abort, flash, g,
    redirect, render_template, request, url_for
)

from app.routes.planning import planning_access_required

from app.services.subject_service import get_subjects

from app.services.availability_occurrence_service import (
    get_student_timezone,
    local_to_utc
)

from app.services.task_service import (
    get_task_types,
    get_main_tasks,
    get_main_task,
    get_executable_task,
    get_task_summary,
    create_main_task,
    update_main_task,
    add_subtask,
    update_executable_task,
    delete_main_task
)


tasks_bp = Blueprint(
    "tasks",
    __name__,
    url_prefix="/tasks"
)


def optional_integer(value):

    return int(value) if value else None


def read_deadline(value, student_timezone):

    if not value:
        return None

    local_datetime = datetime.fromisoformat(value)

    if local_datetime.tzinfo is not None:
        raise ValueError("Invalid local deadline.")

    return local_to_utc(
        local_datetime.date(),
        local_datetime.time(),
        student_timezone
    )


def display_deadline(value, student_timezone):

    if value is None:
        return ""

    return value.replace(
        tzinfo=timezone.utc
    ).astimezone(
        student_timezone
    ).strftime("%Y-%m-%dT%H:%M")


def read_main_form(student_timezone):

    return {
        "title": request.form.get("title", ""),
        "subject_id": optional_integer(
            request.form.get("subject_id")
        ),
        "task_type_id": int(
            request.form.get("task_type_id", "")
        ),
        "other_task_type_name": request.form.get(
            "other_task_type_name", ""
        ),
        "importance": int(
            request.form.get("importance", "")
        ),
        "notes": request.form.get("notes", ""),
        "deadline_at_utc": read_deadline(
            request.form.get("deadline", ""),
            student_timezone
        )
    }


def parse_duration_minutes(hours_value, minutes_value, total_value, field_name):

    if hours_value not in (None, "") or minutes_value not in (None, ""):

        try:

            hours = int(hours_value or 0)
            minutes = int(minutes_value or 0)

        except ValueError as error:

            raise ValueError(
                f"{field_name} must use whole numbers."
            ) from error

        if hours < 0:

            raise ValueError(
                f"{field_name} hours cannot be negative."
            )

        if not 0 <= minutes <= 59:

            raise ValueError(
                f"{field_name} minutes must be between 0 and 59."
            )

        total = (hours * 60) + minutes

    else:

        try:

            total = int(total_value)

        except ValueError as error:

            raise ValueError(
                f"{field_name} is required."
            ) from error

    if total < 1:

        raise ValueError(
            f"{field_name} must be at least 1 minute."
        )

    return total


def read_unit_form():

    return {
        "remaining_focus_minutes": parse_duration_minutes(
            request.form.get("remaining_focus_hours", ""),
            request.form.get(
                "remaining_focus_extra_minutes", ""
            ),
            request.form.get(
                "remaining_focus_minutes", ""
            ),
            "Remaining focus time"
        ),
        "difficulty": int(
            request.form.get("difficulty", "")
        ),
        "splitting_allowed": (
            request.form.get("splitting_allowed") == "yes"
        )
    }


def read_subtask_form():

    values = read_unit_form()

    values.update({
        "subtask_title": request.form.get(
            "subtask_title", ""
        ),
        "task_type_id": optional_integer(
            request.form.get("task_type_id")
        ),
        "other_task_type_name": request.form.get(
            "other_task_type_name", ""
        )
    })

    return values


def read_initial_subtasks():

    titles = request.form.getlist("subtask_title[]")
    totals = request.form.getlist("subtask_minutes[]")
    hours = request.form.getlist("subtask_hours[]")
    extra_minutes = request.form.getlist(
        "subtask_extra_minutes[]"
    )
    difficulties = request.form.getlist("subtask_difficulty[]")
    splitting = request.form.getlist("subtask_splitting[]")

    if not (
        len(titles) == len(totals)
        == len(hours) == len(extra_minutes)
        == len(difficulties) == len(splitting)
    ):
        raise ValueError("Incomplete subtask information.")

    subtasks = []

    for title, total, hour_value, minute_value, difficulty, allow_split in zip(
        titles,
        totals,
        hours,
        extra_minutes,
        difficulties,
        splitting
    ):

        subtasks.append({
            "subtask_title": title,
            "remaining_focus_minutes": parse_duration_minutes(
                hour_value,
                minute_value,
                total,
                "Subtask focus time"
            ),
            "difficulty": int(difficulty),
            "splitting_allowed": allow_split == "yes"
        })

    return subtasks


def owned_task_or_404(main_task_id):

    task = get_main_task(
        g.current_user.user_id,
        main_task_id
    )

    if task is None:
        abort(404)

    return task


def owned_unit_or_404(main_task_id, task_id):

    unit = get_executable_task(
        g.current_user.user_id,
        task_id
    )

    if unit is None or unit.main_task_id != main_task_id:
        abort(404)

    return unit


def form_context():

    user_id = g.current_user.user_id

    return {
        "subjects": get_subjects(user_id),
        "task_types": get_task_types(),
        "student_timezone": str(
            get_student_timezone(user_id)
        )
    }


# ========================================
# TASK LIST
# ========================================

@tasks_bp.get("/")
@planning_access_required
def index():

    user_id = g.current_user.user_id

    student_timezone = get_student_timezone(user_id)

    summaries = []

    for task in get_main_tasks(user_id):

        summary = get_task_summary(
            user_id,
            task.main_task_id
        )

        summary["local_deadline"] = display_deadline(
            task.deadline_at_utc,
            student_timezone
        )

        summaries.append(summary)

    return render_template(
        "tasks/index.html",
        summaries=summaries,
        **form_context()
    )


# ========================================
# CREATE MAIN TASK
# ========================================

@tasks_bp.route("/create", methods=["GET", "POST"])
@planning_access_required
def create():

    user_id = g.current_user.user_id

    if request.method == "POST":

        try:

            values = read_main_form(
                get_student_timezone(user_id)
            )

            kind = request.form.get("task_kind", "")

            if kind == "STANDALONE":

                values.update(read_unit_form())

            elif kind == "GROUP":

                values["subtasks"] = read_initial_subtasks()

            else:

                raise ValueError("Invalid task structure.")

            task = create_main_task(
                user_id=user_id,
                task_kind=kind,
                **values
            )

            flash("Academic task created successfully.", "success")

            return redirect(
                url_for(
                    "tasks.detail",
                    main_task_id=task.main_task_id
                )
            )

        except ValueError as error:

            flash(str(error), "error")

            return render_template(
                "tasks/form.html",
                task=None,
                form_data=request.form,
                **form_context()
            ), 400

    return render_template(
        "tasks/form.html",
        task=None,
        form_data={},
        **form_context()
    )


# ========================================
# VIEW MAIN TASK AND SUBTASKS
# ========================================

@tasks_bp.get("/<int:main_task_id>")
@planning_access_required
def detail(main_task_id):

    user_id = g.current_user.user_id

    task = owned_task_or_404(main_task_id)

    summary = get_task_summary(
        user_id,
        main_task_id
    )

    return render_template(
        "tasks/detail.html",
        task=task,
        summary=summary,
        local_deadline=display_deadline(
            task.deadline_at_utc,
            get_student_timezone(user_id)
        ),
        **form_context()
    )


# ========================================
# EDIT MAIN TASK
# ========================================

@tasks_bp.route(
    "/<int:main_task_id>/edit",
    methods=["GET", "POST"]
)
@planning_access_required
def edit(main_task_id):

    user_id = g.current_user.user_id

    task = owned_task_or_404(main_task_id)

    student_timezone = get_student_timezone(user_id)

    if request.method == "POST":

        try:

            update_main_task(
                user_id=user_id,
                main_task_id=main_task_id,
                **read_main_form(student_timezone)
            )

            flash("Academic task updated successfully.", "success")

            return redirect(
                url_for(
                    "tasks.detail",
                    main_task_id=main_task_id
                )
            )

        except ValueError as error:

            flash(str(error), "error")

            return render_template(
                "tasks/form.html",
                task=task,
                form_data=request.form,
                **form_context()
            ), 400

    form_data = {
        "title": task.title,
        "subject_id": task.subject_id,
        "task_type_id": task.task_type_id,
        "other_task_type_name": task.other_task_type_name or "",
        "importance": task.importance,
        "notes": task.notes or "",
        "task_kind": task.task_kind,
        "deadline": display_deadline(
            task.deadline_at_utc,
            student_timezone
        )
    }

    return render_template(
        "tasks/form.html",
        task=task,
        form_data=form_data,
        **form_context()
    )


# ========================================
# ADD SUBTASK
# ========================================

@tasks_bp.post("/<int:main_task_id>/subtasks/create")
@planning_access_required
def create_subtask(main_task_id):

    owned_task_or_404(main_task_id)

    try:

        add_subtask(
            user_id=g.current_user.user_id,
            main_task_id=main_task_id,
            **read_subtask_form()
        )

        flash("Subtask added successfully.", "success")

    except ValueError as error:

        flash(str(error), "error")

    return redirect(
        url_for(
            "tasks.detail",
            main_task_id=main_task_id
        )
    )


# ========================================
# EDIT EXECUTABLE TASK
# ========================================

@tasks_bp.route(
    "/<int:main_task_id>/units/<int:task_id>/edit",
    methods=["GET", "POST"]
)
@planning_access_required
def edit_unit(main_task_id, task_id):

    task = owned_task_or_404(main_task_id)

    unit = owned_unit_or_404(
        main_task_id,
        task_id
    )

    if request.method == "POST":

        try:

            values = (
                read_subtask_form()
                if unit.unit_kind == "SUBTASK"
                else read_unit_form()
            )

            update_executable_task(
                user_id=g.current_user.user_id,
                main_task_id=main_task_id,
                task_id=task_id,
                **values
            )

            flash("Study task updated successfully.", "success")

            return redirect(
                url_for(
                    "tasks.detail",
                    main_task_id=main_task_id
                )
            )

        except ValueError as error:

            flash(str(error), "error")

            return render_template(
                "tasks/edit_unit.html",
                task=task,
                unit=unit,
                form_data=request.form,
                **form_context()
            ), 400

    form_data = {
        "subtask_title": unit.subtask_title or "",
        "task_type_id": unit.task_type_id,
        "other_task_type_name": unit.other_task_type_name or "",
        "remaining_focus_minutes": unit.remaining_focus_minutes,
        "difficulty": unit.difficulty,
        "splitting_allowed": (
            "yes" if unit.splitting_allowed else "no"
        )
    }

    return render_template(
        "tasks/edit_unit.html",
        task=task,
        unit=unit,
        form_data=form_data,
        **form_context()
    )


# ========================================
# SOFT DELETE MAIN TASK
# ========================================

@tasks_bp.post("/<int:main_task_id>/delete")
@planning_access_required
def delete(main_task_id):

    owned_task_or_404(main_task_id)

    try:

        delete_main_task(
            g.current_user.user_id,
            main_task_id
        )

        flash("Academic task deleted successfully.", "success")

    except ValueError as error:

        flash(str(error), "error")

    return redirect(url_for("tasks.index"))
