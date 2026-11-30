from app.services.schedule_persistence_service import (
    execute
)


def get_study_history(user_id):

    records = execute("""
        SELECT
            wl.work_log_id,
            wl.session_id,
            wl.actual_study_minutes,
            wl.actual_break_minutes,
            wl.outcome,
            wl.remaining_work_minutes_after,
            wl.verification_state,
            wl.student_note,
            wl.recorded_at_utc,
            ws.opened_at_utc,
            ws.closed_at_utc,
            et.task_id,
            et.subtask_title,
            mt.title AS main_task_title
        FROM work_logs wl
        JOIN work_sessions ws
            ON ws.session_id = wl.session_id
        JOIN executable_tasks et
            ON et.task_id = ws.task_id
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE mt.user_id = :user_id
        ORDER BY
            wl.recorded_at_utc DESC,
            wl.work_log_id DESC
    """, {
        "user_id": user_id
    }).mappings().all()

    return [dict(record) for record in records]


def calculate_study_statistics(records):

    verified = [
        record for record in records
        if record["verification_state"] == "VERIFIED"
    ]

    uncertain = [
        record for record in records
        if record["verification_state"] == "UNCERTAIN"
    ]

    conflicted = [
        record for record in records
        if record["verification_state"] == "CONFLICTED"
    ]

    focus = sum(
        record["actual_study_minutes"]
        for record in verified
    )

    breaks = sum(
        record["actual_break_minutes"]
        for record in verified
    )

    completed = {
        record["task_id"]
        for record in verified
        if record["outcome"] == "COMPLETED"
    }

    return {

        "total_sessions": len(records),

        "verified_sessions": len(verified),

        "uncertain_sessions": len(uncertain),

        "conflicted_sessions": len(conflicted),

        "verified_focus_minutes": focus,

        "verified_break_minutes": breaks,

        "completed_task_count": len(completed),

        "average_focus_minutes": (
            round(focus / len(verified), 1)
            if verified else 0
        )

    }


def get_study_history_dashboard(user_id):

    records = get_study_history(user_id)

    return {

        "records": records,

        "statistics": calculate_study_statistics(
            records
        )

    }


def get_work_log_revision_history(
    user_id,
    work_log_id
):

    owned = execute("""
        SELECT wl.work_log_id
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
    }).scalar_one_or_none()

    if owned is None:
        return None

    records = execute("""
        SELECT *
        FROM work_log_revisions
        WHERE work_log_id = :work_log_id
        ORDER BY revision_number DESC
    """, {
        "work_log_id": work_log_id
    }).mappings().all()

    return [dict(record) for record in records]