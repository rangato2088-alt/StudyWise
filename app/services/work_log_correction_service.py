
from app.extensions import db

from app.services.planning_period_service import (
    lock_student
)

from app.services.task_service import (
    increment_planning_revisions
)

from app.services.study_progress_service import (
    normalize_note,
    validate_remaining_minutes
)

from app.services.study_timer_service import (
    lock_owned_task,
    get_active_session
)

from app.services.dependency_service import (
    build_student_graph
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)


def correct_work_log(
    user_id,
    work_log_id,
    outcome,
    remaining_minutes=None,
    student_note=None,
    change_note=None,
    expected_revision=None
):

    try:

        if outcome not in (
            "COMPLETED",
            "PARTIAL"
        ):

            raise ValueError(
                "Unsupported correction outcome."
            )

        student_note = normalize_note(
            student_note
        )

        if not isinstance(change_note, str):

            raise ValueError(
                "A correction reason is required."
            )

        change_note = change_note.strip()

        if not change_note or len(change_note) > 700:

            raise ValueError(
                "Correction reason must contain "
                "1 to 700 characters."
            )

        lock_student(user_id)

        if get_active_session(
            user_id,
            lock=True
        ) is not None:

            raise ValueError(
                "Stop your active timer before "
                "correcting study progress."
            )

        log = execute("""
            SELECT
                wl.*,
                ws.task_id,
                ws.session_state,
                ws.closed_at_utc
            FROM work_logs wl
            JOIN work_sessions ws
                ON ws.session_id = wl.session_id
            JOIN executable_tasks et
                ON et.task_id = ws.task_id
            JOIN main_tasks mt
                ON mt.main_task_id = et.main_task_id
            WHERE wl.work_log_id = :work_log_id
              AND mt.user_id = :user_id
            FOR UPDATE
        """, {

            "work_log_id": work_log_id,

            "user_id": user_id

        }).mappings().one_or_none()

        if log is None:

            raise ValueError(
                "Work log not found."
            )

        if log["verification_state"] != "VERIFIED":

            raise ValueError(
                "Uncertain or conflicted logs "
                "require separate reconciliation."
            )

        if log["session_state"] != "FINALIZED":

            raise ValueError(
                "Study session is not finalized."
            )

        if log["outcome"] not in (
            "COMPLETED",
            "PARTIAL"
        ):

            raise ValueError(
                "This outcome requires separate review."
            )

        task_id = log["task_id"]

        task = lock_owned_task(
            user_id,
            task_id
        )

        # Prevent older records from overwriting
        # newer study sessions or pending reviews.

        newer_sessions = execute("""
            SELECT COUNT(*)
            FROM work_sessions
            WHERE task_id = :task_id
              AND (
                  opened_at_utc > :closed_at
                  OR (
                      opened_at_utc = :closed_at
                      AND session_id > :session_id
                  )
                  OR session_id > :session_id
              )
        """, {

            "task_id": task_id,

            "closed_at": log["closed_at_utc"],

            "session_id": log["session_id"]

        }).scalar()

        if newer_sessions:

            raise ValueError(
                "A newer study session exists. "
                "This historical outcome cannot "
                "be directly corrected."
            )

        # Protect academic changes made outside
        # the original work log.

        if task["remaining_focus_minutes"] != (
            log["remaining_work_minutes_after"]
        ):

            raise ValueError(
                "Academic workload has changed "
                "since this log was recorded."
            )

        expected_state = (
            "COMPLETED"
            if log["outcome"] == "COMPLETED"
            else "IN_PROGRESS"
        )

        if task["progress_state"] != expected_state:

            raise ValueError(
                "Academic progress has changed."
            )

        revision_number = execute("""
            SELECT COALESCE(MAX(revision_number), 0)
            FROM work_log_revisions
            WHERE work_log_id = :work_log_id
        """, {
            "work_log_id": work_log_id
        }).scalar()

        if (
            expected_revision is not None
            and expected_revision != revision_number
        ):

            raise ValueError(
                "This work log was recently corrected. "
                "Refresh the review before continuing."
            )

        now = utc_now()

        if outcome == "COMPLETED":

            if remaining_minutes not in (None, 0):

                raise ValueError(
                    "Completed tasks must have "
                    "zero remaining workload."
                )

            new_remaining = 0

            new_state = "COMPLETED"

            completed_at = (
                task["completed_at_utc"] or now
            )

        else:

            new_remaining = (
                validate_remaining_minutes(
                    remaining_minutes
                )
            )

            new_state = "IN_PROGRESS"

            completed_at = None

        # Reopening a completed prerequisite
        # may invalidate dependent academic work.

        if (
            task["progress_state"] == "COMPLETED"
            and new_state != "COMPLETED"
        ):

            graph = build_student_graph(user_id)

            if graph.get_all_dependents(task_id):

                raise ValueError(
                    "This completed task has dependent "
                    "academic tasks. Reopening requires "
                    "a separate dependency review."
                )

        progress_changed = (

            task["remaining_focus_minutes"]
            != new_remaining

            or task["progress_state"]
            != new_state

        )

        log_changed = (

            log["outcome"] != outcome

            or log["remaining_work_minutes_after"]
            != new_remaining

            or log["student_note"] != student_note

        )

        if not log_changed:

            raise ValueError(
                "No correction has been made."
            )

        # ====================================
        # ARCHIVE THE PREVIOUS RECORD
        # ====================================

        next_revision = revision_number + 1

        execute("""
            INSERT INTO work_log_revisions (
                work_log_id,
                revision_number,
                actual_study_minutes,
                actual_break_minutes,
                outcome,
                remaining_work_minutes_after,
                verification_state,
                student_note,
                change_note,
                changed_at_utc
            )
            SELECT
                work_log_id,
                :revision,
                actual_study_minutes,
                actual_break_minutes,
                outcome,
                remaining_work_minutes_after,
                verification_state,
                student_note,
                :change_note,
                :now
            FROM work_logs
            WHERE work_log_id = :work_log_id
        """, {

            "work_log_id": work_log_id,

            "revision": next_revision,

            "change_note": change_note,

            "now": now

        })

        # ====================================
        # UPDATE ACADEMIC OUTCOME ONLY
        # ====================================

        execute("""
            UPDATE work_logs
            SET outcome = :outcome,
                remaining_work_minutes_after = :remaining,
                student_note = :note,
                updated_at_utc = :now
            WHERE work_log_id = :work_log_id
        """, {

            "work_log_id": work_log_id,

            "outcome": outcome,

            "remaining": new_remaining,

            "note": student_note,

            "now": now

        })

        # Actual timer durations are never modified.

        if progress_changed:

            execute("""
                UPDATE executable_tasks
                SET remaining_focus_minutes = :remaining,
                    progress_state = :state,
                    completed_at_utc = :completed_at,
                    updated_at_utc = :now
                WHERE task_id = :task_id
            """, {

                "task_id": task_id,

                "remaining": new_remaining,

                "state": new_state,

                "completed_at": completed_at,

                "now": now

            })

            increment_planning_revisions(
                user_id
            )

        db.session.commit()

        return {

            "work_log_id": work_log_id,

            "revision_number": next_revision,

            "actual_study_minutes": (
                log["actual_study_minutes"]
            ),

            "actual_break_minutes": (
                log["actual_break_minutes"]
            ),

            "outcome": outcome,

            "remaining_focus_minutes": new_remaining,

            "progress_state": new_state,

            "progress_changed": progress_changed

        }

    except Exception:

        db.session.rollback()

        raise
