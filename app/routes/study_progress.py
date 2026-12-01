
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

from app.services.schedule_persistence_service import (
    execute
)

from app.services.study_progress_service import (
    get_progress_review,
    confirm_study_progress
)


study_progress_bp = Blueprint(
    "study_progress",
    __name__,
    url_prefix="/study-progress"
)


# ========================================
# PENDING STUDY REVIEWS
# ========================================

@study_progress_bp.get("/")
@planning_access_required
def index():

    user_id = g.current_user.user_id

    sessions = execute("""
        SELECT
            ws.session_id,
            ws.opened_at_utc,
            ws.closed_at_utc,
            mt.title AS main_task_title,
            et.subtask_title
        FROM work_sessions ws
        JOIN executable_tasks et
            ON et.task_id = ws.task_id
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE mt.user_id = :user_id
          AND ws.session_state = 'REVIEW_REQUIRED'
        ORDER BY
            ws.closed_at_utc DESC,
            ws.session_id DESC
    """, {

        "user_id": user_id

    }).mappings().all()

    return render_template(

        "study_progress/index.html",

        sessions=sessions

    )


# ========================================
# VIEW PROGRESS REVIEW
# ========================================

@study_progress_bp.get("/<int:session_id>")
@planning_access_required
def review(session_id):

    user_id = g.current_user.user_id

    review_data = get_progress_review(

        user_id,

        session_id

    )

    if review_data is None:

        abort(404)

    return render_template(

        "study_progress/review.html",

        review=review_data

    )


# ========================================
# CONFIRM ACADEMIC PROGRESS
# ========================================

@study_progress_bp.post(
    "/<int:session_id>/confirm"
)
@planning_access_required
def confirm(session_id):

    user_id = g.current_user.user_id

    review_data = get_progress_review(
        user_id,
        session_id
    )

    if review_data is None:

        abort(404)

    try:

        outcome = request.form.get("outcome")

        remaining_minutes = None

        raw_remaining = request.form.get(
            "remaining_minutes", ""
        ).strip()

        if outcome == "PARTIAL":

            if not raw_remaining.isascii() or not raw_remaining.isdigit():

                raise ValueError(
                    "Enter a valid remaining workload."
                )

            if len(raw_remaining) > 10:

                raise ValueError(
                    "Remaining workload is too large."
                )

            remaining_minutes = int(
                raw_remaining
            )

        result = confirm_study_progress(

            user_id=user_id,

            session_id=session_id,

            outcome=outcome,

            remaining_minutes=remaining_minutes,

            student_note=request.form.get(
                "student_note"
            )

        )

        flash(
            "Study progress saved successfully.",
            "success"
        )

        if result["progress_changed"]:

            flash(

                "Academic workload updated. "
                "Existing approved schedules may "
                "require recovery.",

                "success"

            )

    except ValueError as error:

        flash(str(error), "error")

        # Re-read after the service rollback: another request may have
        # finalized the session while this form was open.
        latest = get_progress_review(user_id, session_id)
        if latest is not None and latest["can_confirm"]:
            return render_template(
                "study_progress/review.html",
                review=latest,
                form_data=request.form
            ), 400

    return redirect(
        url_for(
            "study_progress.review",
            session_id=session_id
        )
    )
