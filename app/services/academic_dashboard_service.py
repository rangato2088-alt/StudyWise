import json
from datetime import timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.task_service import get_main_tasks

from app.services.dependency_service import (
    get_dependency_status,
    get_student_units
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)


def get_academic_dashboard(user_id):

    now = utc_now()

    tasks = get_main_tasks(user_id)

    units = get_student_units(user_id)

    status = get_dependency_status(user_id)

    pending = [
        unit for unit in units
        if unit.progress_state != "COMPLETED"
    ]

    completed = [
        unit for unit in units
        if unit.progress_state == "COMPLETED"
    ]

    periods = execute(
        """
        SELECT
            pp.period_id,
            pp.start_date,
            pp.end_date,
            pp.period_status,
            pp.input_revision,
            av.version_id,
            av.version_number,
            sp.source_input_revision,
            sp.summary
        FROM planning_periods pp
        LEFT JOIN approved_schedule_versions av
            ON av.period_id = pp.period_id
            AND av.superseded_at_utc IS NULL
        LEFT JOIN schedule_proposals sp
            ON sp.proposal_id = av.approved_proposal_id
        WHERE pp.user_id = :user_id
          AND pp.period_status IN ('DRAFT', 'ACTIVE')
        ORDER BY
            CASE WHEN pp.period_status = 'ACTIVE'
                 THEN 0 ELSE 1 END,
            pp.start_date,
            pp.period_id
        """,
        {"user_id": user_id}
    ).mappings().all()

    calendars = []

    for row in periods:

        period = dict(row)

        summary = json.loads(
            period.pop("summary") or "{}"
        )

        period["summary"] = summary

        period["needs_recovery"] = (
            period["version_id"] is not None
            and period["input_revision"]
            != period["source_input_revision"]
        )

        period["upcoming_sessions"] = 0

        if period["version_id"] is not None:

            period["upcoming_sessions"] = execute(
                """
                SELECT COUNT(*)
                FROM approved_schedule_blocks
                WHERE version_id = :version_id
                  AND block_kind = 'STUDY'
                  AND start_at_utc >= :now
                """,
                {
                    "version_id": period["version_id"],
                    "now": now
                }
            ).scalar()

        calendars.append(period)

    # Read-only, ownership-scoped agenda. Never start a timer automatically.
    tz_name = execute("SELECT timezone_name FROM user_preferences WHERE user_id=:uid", {"uid": user_id}).scalar_one_or_none() or "UTC"
    try:
        zone = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        zone = timezone.utc
        tz_name = "UTC"
    def local(value):
        return value.replace(tzinfo=timezone.utc).astimezone(zone) if value.tzinfo is None else value.astimezone(zone)
    local_now = local(now)
    agenda = execute("""
        SELECT b.start_at_utc, b.end_at_utc, pp.period_id,
               mt.title, et.subtask_title
        FROM approved_schedule_blocks b
        JOIN approved_schedule_versions av ON av.version_id=b.version_id
        JOIN planning_periods pp ON pp.period_id=av.period_id
        JOIN executable_tasks et ON et.task_id=b.task_id
        JOIN main_tasks mt ON mt.main_task_id=et.main_task_id
        WHERE pp.user_id=:uid AND mt.user_id=:uid
          AND pp.period_status IN ('DRAFT','ACTIVE') AND av.superseded_at_utc IS NULL
          AND b.block_kind='STUDY' AND b.start_at_utc>=:now
          AND mt.deleted_at_utc IS NULL AND et.progress_state<>'COMPLETED'
        ORDER BY b.start_at_utc,b.approved_block_id LIMIT 5
    """, {"uid": user_id, "now": now}).mappings().all()
    upcoming = [dict(row, local_start=local(row['start_at_utc']), local_end=local(row['end_at_utc'])) for row in agenda]
    due = execute("""
        SELECT mt.main_task_id, mt.title, mt.deadline_at_utc,
               SUM(et.remaining_focus_minutes) AS remaining_minutes
        FROM main_tasks mt JOIN executable_tasks et ON et.main_task_id=mt.main_task_id
        WHERE mt.user_id=:uid AND mt.deleted_at_utc IS NULL
          AND mt.deadline_at_utc IS NOT NULL AND et.progress_state<>'COMPLETED'
        GROUP BY mt.main_task_id, mt.title, mt.deadline_at_utc
        ORDER BY mt.deadline_at_utc, mt.main_task_id LIMIT 5
    """, {"uid": user_id}).mappings().all()
    deadlines = [dict(row, local_deadline=local(row['deadline_at_utc']), overdue=local(row['deadline_at_utc']) < local_now) for row in due]
    return {
        "upcoming": upcoming,
        "deadlines": deadlines,
        "timezone_name": tz_name,
        "local_date": local_now.date(),
        "main_task_count": len(tasks),

        "pending_task_count": len(pending),

        "completed_task_count": len(completed),

        "ready_task_count": len(
            status["ready_task_ids"]
        ),

        "blocked_task_count": len(
            status["blocked_task_ids"]
        ),

        "remaining_focus_minutes": sum(
            unit.remaining_focus_minutes
            for unit in pending
        ),

        "calendars": calendars
    }
