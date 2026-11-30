
from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for
)

from app.routes.planning import (
    planning_access_required
)

from app.services.study_history_service import (
    get_study_history_dashboard,
    get_work_log_revision_history
)

from app.services.work_log_correction_service import (
    correct_work_log
)

from app.services.schedule_persistence_service import (
    execute
)


study_history_bp = Blueprint(
    "study_history",
    __name__,
    url_prefix="/study-history"
)


def get_owned_work_log(user_id, work_log_id):

    record = execute("""
        SELECT
            wl.*,
            mt.title AS main_task_title,
            et.subtask_title,
            ws.session_state
        FROM work_logs wl
        JOIN work_sessions ws
            ON ws.session_id = wl.session_id
        JOIN executable_tasks et
            ON et.task_id = ws.task_id
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE wl.work_log_id = :work_log_id
          AND mt.user_id = :user_id
    """, {

        "work_log_id": work_log_id,

        "user_id": user_id

    }).mappings().one_or_none()

    if record is None:
        abort(404)

    return dict(record)


@study_history_bp.get("/")
@planning_access_required
def index():

    dashboard = get_study_history_dashboard(
        g.current_user.user_id
    )

    return render_template(

        "study_history/index.html",

        history=dashboard

    )


@study_history_bp.get("/<int:work_log_id>/revisions")
@planning_access_required
def revisions(work_log_id):

    records = get_work_log_revision_history(
        g.current_user.user_id,
        work_log_id
    )

    if records is None:
        abort(404)

    return render_template(

        "study_history/revisions.html",

        records=records,

        work_log_id=work_log_id

    )


@study_history_bp.get("/<int:work_log_id>/correct")
@planning_access_required
def correction(work_log_id):

    user_id = g.current_user.user_id

    record = get_owned_work_log(
        user_id,
        work_log_id
    )

    revision_number = execute("""
        SELECT COALESCE(MAX(revision_number), 0)
        FROM work_log_revisions
        WHERE work_log_id = :work_log_id
    """, {

        "work_log_id": work_log_id

    }).scalar()

    eligible = (

        record["verification_state"] == "VERIFIED"

        and record["outcome"] in (
            "COMPLETED",
            "PARTIAL"
        )

        and record["session_state"] == "FINALIZED"

    )

    return render_template(

        "study_history/correction.html",

        record=record,

        revision_number=revision_number,

        eligible=eligible

    )


@study_history_bp.post("/<int:work_log_id>/correct")
@planning_access_required
def save_correction(work_log_id):

    user_id = g.current_user.user_id

    get_owned_work_log(
        user_id,
        work_log_id
    )

    try:

        outcome = request.form.get("outcome")

        revision = request.form.get(
            "expected_revision",
            type=int
        )

        if revision is None or revision < 0:

            raise ValueError(
                "Invalid revision number."
            )

        remaining = None

        if outcome == "PARTIAL":

            raw = request.form.get(
                "remaining_minutes", ""
            ).strip()

            if (
                not raw.isascii()
                or not raw.isdigit()
                or len(raw) > 10
            ):

                raise ValueError(
                    "Enter a valid remaining workload."
                )

            remaining = int(raw)

        result = correct_work_log(

            user_id=user_id,

            work_log_id=work_log_id,

            outcome=outcome,

            remaining_minutes=remaining,

            student_note=request.form.get(
                "student_note"
            ),

            change_note=request.form.get(
                "change_note"
            ),

            expected_revision=revision

        )

        flash(
            "Study record corrected successfully.",
            "success"
        )

        if result["progress_changed"]:

            flash(
                "Academic workload updated. "
                "Calendar recovery may be required.",
                "success"
            )

        return redirect(

            url_for(
                "study_history.revisions",
                work_log_id=work_log_id
            )

        )

    except ValueError as error:

        flash(str(error), "error")

        return redirect(

            url_for(
                "study_history.correction",
                work_log_id=work_log_id
            )

        )
