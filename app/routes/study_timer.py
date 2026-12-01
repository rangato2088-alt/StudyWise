from app.algorithms.timer_recovery import TimerRecovery


from uuid import uuid4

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

from app.models.user_preference import UserPreference

from app.routes.planning import (
    planning_access_required
)

from app.algorithms.focus_capacity import (
    FocusCapacityCalculator
)

from app.algorithms.study_timer import StudyTimer
from app.algorithms.break_reminder import BreakReminder
from app.services.schedule_persistence_service import utc_now

from app.services.dependency_service import (
    get_dependency_status
)

from app.services.schedule_persistence_service import (
    execute
)

from app.services.study_timer_service import (
    get_active_session,
    start_study_session,
    get_study_timer,
    apply_timer_event,
    load_timer_events
)


study_timer_bp = Blueprint(
    "study_timer",
    __name__,
    url_prefix="/study-timer"
)


# ========================================
# GET AVAILABLE ACADEMIC TASKS
# ========================================

def get_available_tasks(user_id):

    tasks = execute("""
        SELECT
            et.task_id,
            et.subtask_title,
            et.remaining_focus_minutes,
            mt.title AS main_task_title
        FROM executable_tasks et
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE mt.user_id = :user_id
          AND mt.deleted_at_utc IS NULL
          AND et.progress_state != 'COMPLETED'
          AND et.remaining_focus_minutes > 0
        ORDER BY
            mt.deadline_at_utc IS NULL,
            mt.deadline_at_utc,
            et.task_id
    """, {
        "user_id": user_id
    }).mappings().all()

    dependency_status = get_dependency_status(
        user_id
    )

    ready = set(
        dependency_status["ready_task_ids"]
    )

    return [
        task for task in tasks
        if task["task_id"] in ready
    ]


# ========================================
# GET STUDY PREFERENCES
# ========================================

def get_pattern(user_id):

    preference = UserPreference.query.filter_by(
        user_id=user_id
    ).one()

    return FocusCapacityCalculator.get_pattern(

        preference.study_style,

        bool(preference.temporary_25_5_trial)

    )


# ========================================
# CALCULATE FOCUS SINCE LAST BREAK
# ========================================

def get_cycle_seconds(timer):

    events = load_timer_events(
        timer["session_id"]
    )

    previous_focus = 0

    for index in range(len(events) - 1, -1, -1):

        event = events[index]

        if event.kind == "END_BREAK":

            previous = StudyTimer.calculate(
                events[:index + 1],
                now=event.occurred_at
            )

            previous_focus = previous.study_seconds

            break

    return max(

        0,

        timer["study_seconds"] - previous_focus

    )


# ========================================
# MAIN TIMER PAGE
# ========================================

@study_timer_bp.get("/")
@planning_access_required
def index():

    user_id = g.current_user.user_id

    active = get_active_session(
        user_id
    )

    if active is not None:

        return redirect(
            url_for(
                "study_timer.session",
                session_id=active["session_id"]
            )
        )

    return render_template(

        "study_timer/index.html",

        tasks=get_available_tasks(user_id),

        pattern=get_pattern(user_id),

        event_uuid=str(uuid4())

    )


# ========================================
# START TIMER
# ========================================

@study_timer_bp.post("/start")
@planning_access_required
def start():

    user_id = g.current_user.user_id

    task_id = request.form.get(
        "task_id",
        type=int
    )

    approved_block_id = request.form.get(
        "approved_block_id",
        type=int
    )

    try:

        if task_id is None:

            raise ValueError(
                "Select an academic task."
            )

        available = {

            task["task_id"]

            for task in get_available_tasks(
                user_id
            )

        }

        if task_id not in available:

            raise ValueError(
                "Task is unavailable or has "
                "unfinished prerequisites."
            )

        session_id = start_study_session(

            user_id=user_id,

            task_id=task_id,

            approved_block_id=approved_block_id,

            event_uuid=request.form.get(
                "event_uuid"
            )

        )

        return redirect(
            url_for(
                "study_timer.session",
                session_id=session_id
            )
        )

    except ValueError as error:

        flash(str(error), "error")

        return redirect(
            url_for("study_timer.index")
        )


# ========================================
# VIEW EXISTING SESSION
# ========================================

@study_timer_bp.get("/session/<int:session_id>")
@planning_access_required
def session(session_id):

    user_id = g.current_user.user_id

    timer = get_study_timer(
        user_id,
        session_id
    )

    if timer is None:

        abort(404)

    pattern = get_pattern(user_id)

    reminder = BreakReminder.calculate(
        load_timer_events(session_id),
        pattern,
        now=utc_now()
    )


    return render_template(

        "study_timer/session.html",

        timer=timer,

        pattern=pattern,

        recovery=TimerRecovery.evaluate(
            load_timer_events(session_id),
            now=utc_now()
        ),

        reminder=reminder,
        cycle_seconds=reminder.focus_cycle_seconds,

        event_uuid=str(uuid4())

    )


# ========================================
# APPLY TIMER ACTION
# ========================================

@study_timer_bp.post(
    "/session/<int:session_id>/event"
)
@planning_access_required
def event(session_id):

    user_id = g.current_user.user_id

    if get_study_timer(
        user_id,
        session_id
    ) is None:

        abort(404)

    try:

        result = apply_timer_event(

            user_id=user_id,

            session_id=session_id,

            event_kind=request.form.get(
                "event_kind"
            ),

            event_uuid=request.form.get(
                "event_uuid"
            )

        )

        if result["needs_review"]:

            return redirect(
                url_for("study_progress.review",
                        session_id=session_id)
            )

    except ValueError as error:

        flash(str(error), "error")

    return redirect(
        url_for(
            "study_timer.session",
            session_id=session_id
        )
    )
