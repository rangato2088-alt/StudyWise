
from flask import (
    Blueprint, flash, g, redirect,
    render_template, request, url_for
)

from app.routes.planning import planning_access_required

from app.services.task_service import get_main_tasks

from app.services.dependency_service import (
    get_student_units,
    get_student_dependencies,
    get_dependency_status,
    create_dependency,
    delete_dependency
)


dependencies_bp = Blueprint(
    "dependencies",
    __name__,
    url_prefix="/dependencies"
)


@dependencies_bp.get("/")
@planning_access_required
def index():

    user_id = g.current_user.user_id

    units = get_student_units(user_id)

    parents = {
        task.main_task_id: task.title
        for task in get_main_tasks(user_id)
    }

    labels = {}

    for unit in units:

        parent_title = parents[unit.main_task_id]

        if unit.subtask_title:

            labels[unit.task_id] = (
                f"{parent_title} / {unit.subtask_title}"
            )

        else:

            labels[unit.task_id] = parent_title

    records = get_student_dependencies(user_id)

    graph_error = None

    try:

        status = get_dependency_status(user_id)

    except ValueError as error:

        graph_error = str(error)

        status = None

    return render_template(
        "dependencies/index.html",
        units=units,
        labels=labels,
        records=records,
        status=status,
        graph_error=graph_error
    )


@dependencies_bp.post("/create")
@planning_access_required
def create():

    try:

        predecessor_id = int(
            request.form.get("predecessor_task_id", "")
        )

        successor_id = int(
            request.form.get("successor_task_id", "")
        )

        create_dependency(
            user_id=g.current_user.user_id,
            predecessor_task_id=predecessor_id,
            successor_task_id=successor_id
        )

        flash(
            "Dependency created successfully.",
            "success"
        )

    except ValueError as error:

        flash(str(error), "error")

    return redirect(
        url_for("dependencies.index")
    )


@dependencies_bp.post(
    "/<int:predecessor_id>/<int:successor_id>/delete"
)
@planning_access_required
def delete(predecessor_id, successor_id):

    try:

        delete_dependency(
            user_id=g.current_user.user_id,
            predecessor_task_id=predecessor_id,
            successor_task_id=successor_id
        )

        flash(
            "Dependency removed successfully.",
            "success"
        )

    except ValueError as error:

        flash(str(error), "error")

    return redirect(
        url_for("dependencies.index")
    )
