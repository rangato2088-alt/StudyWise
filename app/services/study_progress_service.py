from app.algorithms.timer_recovery import TimerRecovery


from app.extensions import db

from app.algorithms.study_timer import StudyTimer

from app.services.planning_period_service import (
    lock_student
)

from app.services.task_service import (
    increment_planning_revisions
)

from app.services.study_timer_service import (
    get_owned_session,
    lock_owned_task,
    load_timer_events
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)


MAX_UNSIGNED_INT = 4294967295

ALLOWED_OUTCOMES = {
    "COMPLETED",
    "PARTIAL",
    "NOT_COMPLETED",
    "UNKNOWN"
}


# ========================================
# VALIDATE STUDENT NOTES
# ========================================

def normalize_note(note):

    if note is None:
        return None

    if not isinstance(note, str):

        raise ValueError(
            "Invalid student note."
        )

    note = note.strip()

    if len(note) > 2000:

        raise ValueError(
            "Student note cannot exceed 2000 characters."
        )

    return note or None


# ========================================
# VALIDATE REMAINING WORKLOAD
# ========================================

def validate_remaining_minutes(value):

    if (
        type(value) is not int
        or value <= 0
        or value > MAX_UNSIGNED_INT
    ):

        raise ValueError(
            "Remaining workload must be a "
            "positive whole number of minutes."
        )

    return value


# ========================================
# VIEW SESSION PROGRESS REVIEW
# ========================================

def get_progress_review(user_id, session_id):

    session = get_owned_session(
        user_id,
        session_id
    )

    if session is None:

        return None

    task = execute("""
        SELECT
            remaining_focus_minutes,
            progress_state
        FROM executable_tasks
        WHERE task_id = :task_id
    """, {
        "task_id": session["task_id"]
    }).mappings().one()

    events = load_timer_events(session_id)

    result = StudyTimer.calculate(
        events,
        now=utc_now()
    )

    existing_log = execute("""
        SELECT *
        FROM work_logs
        WHERE session_id = :session_id
    """, {
        "session_id": session_id
    }).mappings().one_or_none()

    return {

        "session_id": session_id,

        "task_id": session["task_id"],

        "title": (
            session["main_task_title"]
            + (
                " / " + session["subtask_title"]
                if session["subtask_title"]
                else ""
            )
        ),

        "session_state": session["session_state"],

        "timer_state": result.state,

        "actual_study_minutes": result.study_minutes,

        "actual_break_minutes": result.break_minutes,

        "actual_paused_minutes": result.paused_minutes,

        "remaining_focus_minutes": (
            task["remaining_focus_minutes"]
        ),

        "progress_state": task["progress_state"],

        "can_confirm": (
            session["session_state"]
            == "REVIEW_REQUIRED"

            and result.state == "STOPPED"

            and existing_log is None

            and task["progress_state"]
            != "COMPLETED"
        ),

        "recovery": TimerRecovery.evaluate(
            events,
            now=utc_now()
        ),

        "existing_log": (
            dict(existing_log)
            if existing_log is not None
            else None
        )

    }


# ========================================
# CONFIRM STUDENT PROGRESS
# ========================================

def confirm_study_progress(
    user_id,
    session_id,
    outcome,
    remaining_minutes=None,
    student_note=None
):

    try:

        if outcome not in ALLOWED_OUTCOMES:

            raise ValueError(
                "Invalid study outcome."
            )

        student_note = normalize_note(
            student_note
        )

        lock_student(user_id)

        session = get_owned_session(

            user_id,

            session_id,

            lock=True

        )

        if session is None:

            raise ValueError(
                "Study session not found."
            )

        existing = execute("""
            SELECT *
            FROM work_logs
            WHERE session_id = :session_id
            FOR UPDATE
        """, {
            "session_id": session_id
        }).mappings().one_or_none()

        if existing is not None:

            raise ValueError(
                "Study progress has already been confirmed."
            )

        if session["session_state"] != "REVIEW_REQUIRED":

            raise ValueError(
                "Study session is not awaiting review."
            )

        task_id = session["task_id"]

        task = lock_owned_task(
            user_id,
            task_id
        )

        if task["progress_state"] == "COMPLETED":

            raise ValueError(
                "This task is already completed."
            )

        old_remaining = task[
            "remaining_focus_minutes"
        ]

        old_state = task["progress_state"]

        now = utc_now()

        events = load_timer_events(session_id)

        result = StudyTimer.calculate(
            events,
            now=now
        )

        if result.state != "STOPPED":

            raise ValueError(
                "Stop the timer before confirming progress."
            )

        recovery = TimerRecovery.evaluate(
            events,
            now=now
        )

        if recovery.requires_review and outcome != "UNKNOWN":

            raise ValueError(
                "This session contains an unusually long "
                "timer interval. Save it as an uncertain "
                "session for further review."
            )

        # Do not finalize sessions containing
        # unresolved or rejected timer events.

        unverified_events = execute("""
            SELECT COUNT(*)
            FROM timer_events
            WHERE session_id = :session_id
              AND event_state != 'VERIFIED'
        """, {
            "session_id": session_id
        }).scalar()

        if unverified_events:

            raise ValueError(
                "Timer events require further review."
            )

        # Prevent older reviews from overwriting
        # newer confirmed academic progress.

        newer_log = execute("""
            SELECT COUNT(*)
            FROM work_logs wl
            JOIN work_sessions ws
                ON ws.session_id = wl.session_id
            WHERE ws.task_id = :task_id
              AND (
                  ws.closed_at_utc > :closed_at
                  OR (
                      ws.closed_at_utc = :closed_at
                      AND ws.session_id > :session_id
                  )
              )
        """, {

            "task_id": task_id,

            "closed_at": session["closed_at_utc"],

            "session_id": session_id

        }).scalar()

        if newer_log:

            raise ValueError(
                "A newer study session has already "
                "updated this task. Review is required."
            )

        # ====================================
        # DETERMINE ACADEMIC OUTCOME
        # ====================================

        new_remaining = old_remaining

        new_state = old_state

        completed_at = None

        verification = "VERIFIED"

        logged_remaining = old_remaining

        if outcome == "COMPLETED":

            if remaining_minutes not in (None, 0):

                raise ValueError(
                    "Completed tasks must have "
                    "zero remaining workload."
                )

            new_remaining = 0

            logged_remaining = 0

            new_state = "COMPLETED"

            completed_at = now

        elif outcome == "PARTIAL":

            new_remaining = (
                validate_remaining_minutes(
                    remaining_minutes
                )
            )

            logged_remaining = new_remaining

            new_state = "IN_PROGRESS"

        elif outcome == "NOT_COMPLETED":

            if remaining_minutes is not None:

                raise ValueError(
                    "Do not provide a new workload "
                    "for this outcome."
                )

        elif outcome == "UNKNOWN":

            if remaining_minutes is not None:

                raise ValueError(
                    "Unknown progress cannot "
                    "change remaining workload."
                )

            verification = "UNCERTAIN"

            logged_remaining = None

        # ====================================
        # SAVE ACTUAL RECORDED STUDY TIME
        # ====================================

        inserted = execute("""
            INSERT INTO work_logs (
                session_id,
                actual_study_minutes,
                actual_break_minutes,
                outcome,
                remaining_work_minutes_after,
                verification_state,
                student_note,
                recorded_at_utc,
                updated_at_utc
            )
            VALUES (
                :session_id,
                :study,
                :breaks,
                :outcome,
                :remaining,
                :verification,
                :note,
                :now,
                :now
            )
        """, {

            "session_id": session_id,

            "study": result.study_minutes,

            "breaks": result.break_minutes,

            "outcome": outcome,

            "remaining": logged_remaining,

            "verification": verification,

            "note": student_note,

            "now": now

        })

        work_log_id = inserted.lastrowid

        # ====================================
        # UPDATE ACADEMIC TASK
        # ====================================

        progress_changed = (

            old_remaining != new_remaining

            or old_state != new_state

        )

        if progress_changed:

            execute("""
                UPDATE executable_tasks
                SET remaining_focus_minutes = :remaining,
                    progress_state = :state,
                    completed_at_utc = :completed_at,
                    updated_at_utc = :now
                WHERE task_id = :task_id
            """, {

                "remaining": new_remaining,

                "state": new_state,

                "completed_at": completed_at,

                "now": now,

                "task_id": task_id

            })

            increment_planning_revisions(
                user_id
            )

        # ====================================
        # FINALIZE SESSION
        # ====================================

        execute("""
            UPDATE work_sessions
            SET session_state = 'FINALIZED'
            WHERE session_id = :session_id
        """, {
            "session_id": session_id
        })

        db.session.commit()

        return {

            "work_log_id": work_log_id,

            "session_id": session_id,

            "task_id": task_id,

            "actual_study_minutes": result.study_minutes,

            "actual_break_minutes": result.break_minutes,

            "outcome": outcome,

            "previous_remaining_minutes": old_remaining,

            "remaining_focus_minutes": new_remaining,

            "progress_state": new_state,

            "verification_state": verification,

            "progress_changed": progress_changed

        }

    except Exception:

        db.session.rollback()

        raise
