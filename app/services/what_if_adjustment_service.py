
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager

from app.extensions import db

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)

from app.services.planning_period_service import (
    validate_allocation
)

from app.services.what_if_scenario_service import (
    get_scenario,
    lock_owned_scenario,
    validate_editable_scenario,
    invalidate_scenario_previews
)

from app.services.availability_occurrence_service import (
    get_student_timezone
)

from app.services.task_service import (
    validate_text,
    validate_rating,
    validate_focus_minutes,
    validate_splitting_allowed,
    validate_subject,
    validate_task_type,
    validate_deadline,
    get_executable_task
)

from app.services.schedule_lock_service import (
    get_latest_lock_event
)


# ========================================
# ADJUSTMENT TRANSACTION
# ========================================

@contextmanager
def edit_scenario(user_id, scenario_id):

    try:

        period, scenario = lock_owned_scenario(
            user_id, scenario_id
        )

        validate_editable_scenario(scenario)

        now = utc_now()

        yield period, scenario, now

        invalidate_scenario_previews(
            scenario_id,
            period["period_id"],
            now
        )

        execute("""
            UPDATE what_if_scenarios
            SET scenario_status = 'DRAFT',
                updated_at_utc = :now
            WHERE scenario_id = :scenario_id
        """, {
            "scenario_id": scenario_id,
            "now": now
        })

        db.session.commit()

    except Exception:

        db.session.rollback()

        raise


# ========================================
# ALLOCATION ADJUSTMENT
# ========================================

def set_allocation(user_id, scenario_id, percent):

    with edit_scenario(user_id, scenario_id):

        validate_allocation(percent)

        execute("""
            INSERT INTO scenario_period_adjustments (
                scenario_id,
                proposed_allocation_percent
            )
            VALUES (
                :scenario_id,
                :percent
            )
            ON DUPLICATE KEY UPDATE
                proposed_allocation_percent = :percent
        """, {
            "scenario_id": scenario_id,
            "percent": percent
        })


def clear_allocation(user_id, scenario_id):

    with edit_scenario(user_id, scenario_id):

        execute("""
            DELETE FROM scenario_period_adjustments
            WHERE scenario_id = :scenario_id
        """, {
            "scenario_id": scenario_id
        })


# ========================================
# AVAILABILITY ADJUSTMENTS
# ========================================

def normalize_utc(value):

    if not isinstance(value, datetime):

        raise ValueError("Invalid availability datetime.")

    if value.utcoffset() is not None:

        value = value.astimezone(
            timezone.utc
        ).replace(tzinfo=None)

    if value.second or value.microsecond:

        raise ValueError(
            "Availability must use whole-minute boundaries."
        )

    return value


def add_availability_adjustment(
    user_id,
    scenario_id,
    kind,
    start,
    end
):

    with edit_scenario(
        user_id, scenario_id
    ) as (period, scenario, now):

        if kind not in ("ADD", "REMOVE"):

            raise ValueError(
                "Invalid availability adjustment type."
            )

        start = normalize_utc(start)

        end = normalize_utc(end)

        if start < now or end <= start:

            raise ValueError(
                "A valid future interval is required."
            )

        zone = get_student_timezone(user_id)

        local_start = start.replace(
            tzinfo=timezone.utc
        ).astimezone(zone).date()

        local_end = (
            end - timedelta(microseconds=1)
        ).replace(
            tzinfo=timezone.utc
        ).astimezone(zone).date()

        if (
            local_start < period["start_date"]
            or local_end > period["end_date"]
        ):

            raise ValueError(
                "Availability is outside the planning period."
            )

        overlap = execute("""
            SELECT COUNT(*)
            FROM scenario_availability_adjustments
            WHERE scenario_id = :scenario_id
              AND start_at_utc < :end
              AND end_at_utc > :start
        """, {
            "scenario_id": scenario_id,
            "start": start,
            "end": end
        }).scalar_one()

        if overlap:

            raise ValueError(
                "Scenario availability adjustments "
                "cannot overlap."
            )

        result = execute("""
            INSERT INTO scenario_availability_adjustments (
                scenario_id,
                adjustment_kind,
                start_at_utc,
                end_at_utc
            )
            VALUES (
                :scenario_id,
                :kind,
                :start,
                :end
            )
        """, {
            "scenario_id": scenario_id,
            "kind": kind,
            "start": start,
            "end": end
        })

        return result.lastrowid


def remove_availability_adjustment(
    user_id,
    scenario_id,
    adjustment_id
):

    with edit_scenario(user_id, scenario_id):

        result = execute("""
            DELETE FROM scenario_availability_adjustments
            WHERE scenario_id = :scenario_id
              AND adjustment_id = :adjustment_id
        """, {
            "scenario_id": scenario_id,
            "adjustment_id": adjustment_id
        })

        if result.rowcount != 1:

            raise ValueError(
                "Availability adjustment not found."
            )


# ========================================
# EXISTING TASK WORKLOAD
# ========================================

def set_task_workload(
    user_id,
    scenario_id,
    task_id,
    minutes
):

    with edit_scenario(user_id, scenario_id):

        validate_focus_minutes(minutes)

        if type(task_id) is not int or task_id <= 0:

            raise ValueError("Invalid task identifier.")

        task = get_executable_task(
            user_id, task_id
        )

        if task is None:

            raise ValueError("Academic task not found.")

        if task.progress_state == "COMPLETED":

            raise ValueError(
                "Completed tasks cannot be adjusted."
            )

        execute("""
            INSERT INTO scenario_task_adjustments (
                scenario_id,
                task_id,
                proposed_remaining_focus_minutes
            )
            VALUES (
                :scenario_id,
                :task_id,
                :minutes
            )
            ON DUPLICATE KEY UPDATE
                proposed_remaining_focus_minutes = :minutes
        """, {
            "scenario_id": scenario_id,
            "task_id": task_id,
            "minutes": minutes
        })


def clear_task_workload(
    user_id,
    scenario_id,
    task_id
):

    with edit_scenario(user_id, scenario_id):

        result = execute("""
            DELETE FROM scenario_task_adjustments
            WHERE scenario_id = :scenario_id
              AND task_id = :task_id
        """, {
            "scenario_id": scenario_id,
            "task_id": task_id
        })

        if result.rowcount != 1:

            raise ValueError(
                "Task adjustment not found."
            )


# ========================================
# HYPOTHETICAL ACADEMIC TASK
# ========================================

def add_hypothetical_task(
    user_id,
    scenario_id,
    title,
    task_type_id,
    importance,
    difficulty,
    estimated_focus_minutes,
    splitting_allowed=True,
    subject_id=None,
    other_task_type_name=None,
    deadline_at_utc=None
):

    with edit_scenario(user_id, scenario_id):

        title = validate_text(
            title, "Task title", 240
        )

        importance = validate_rating(
            importance, "Importance"
        )

        difficulty = validate_rating(
            difficulty, "Difficulty"
        )

        minutes = validate_focus_minutes(
            estimated_focus_minutes
        )

        splitting_allowed = (
            validate_splitting_allowed(
                splitting_allowed
            )
        )

        subject_id = validate_subject(
            user_id, subject_id
        )

        task_type_id, custom_type = (
            validate_task_type(
                task_type_id,
                other_task_type_name
            )
        )

        deadline = validate_deadline(
            deadline_at_utc
        )

        result = execute("""
            INSERT INTO scenario_hypothetical_tasks (
                scenario_id,
                title,
                subject_id,
                task_type_id,
                other_task_type_name,
                deadline_at_utc,
                importance,
                difficulty,
                estimated_focus_minutes,
                splitting_allowed
            )
            VALUES (
                :scenario_id,
                :title,
                :subject_id,
                :task_type_id,
                :custom_type,
                :deadline,
                :importance,
                :difficulty,
                :minutes,
                :splitting
            )
        """, {
            "scenario_id": scenario_id,
            "title": title,
            "subject_id": subject_id,
            "task_type_id": task_type_id,
            "custom_type": custom_type,
            "deadline": deadline,
            "importance": importance,
            "difficulty": difficulty,
            "minutes": minutes,
            "splitting": splitting_allowed
        })

        return result.lastrowid


def remove_hypothetical_task(
    user_id,
    scenario_id,
    hypothetical_task_id
):

    with edit_scenario(user_id, scenario_id):

        result = execute("""
            DELETE FROM scenario_hypothetical_tasks
            WHERE scenario_id = :scenario_id
              AND hypothetical_task_id = :task_id
        """, {
            "scenario_id": scenario_id,
            "task_id": hypothetical_task_id
        })

        if result.rowcount != 1:

            raise ValueError(
                "Hypothetical task not found."
            )


# ========================================
# SIMULATED MISSED SESSION
# ========================================

def add_missed_block(
    user_id,
    scenario_id,
    approved_block_id
):

    with edit_scenario(
        user_id, scenario_id
    ) as (period, scenario, now):

        if (
            type(approved_block_id) is not int
            or approved_block_id <= 0
        ):

            raise ValueError("Invalid block identifier.")

        block = execute("""
            SELECT ab.*
            FROM approved_schedule_blocks ab
            JOIN approved_schedule_versions av
                ON av.version_id = ab.version_id
            WHERE ab.approved_block_id = :block_id
              AND av.period_id = :period_id
              AND av.superseded_at_utc IS NULL
              AND ab.block_kind = 'STUDY'
              AND ab.start_at_utc > :now
              AND NOT EXISTS (
                  SELECT 1
                  FROM work_sessions ws
                  WHERE ws.approved_block_id =
                        ab.approved_block_id
              )
        """, {
            "block_id": approved_block_id,
            "period_id": period["period_id"],
            "now": now
        }).mappings().one_or_none()

        if block is None:

            raise ValueError(
                "An unused future study session "
                "is required."
            )

        event = get_latest_lock_event(
            approved_block_id
        )

        if event and event["event_kind"] == "LOCK":

            raise ValueError(
                "Unlock this session before "
                "simulating a missed session."
            )

        existing = execute("""
            SELECT COUNT(*)
            FROM scenario_missed_blocks
            WHERE scenario_id = :scenario_id
              AND approved_block_id = :block_id
        """, {
            "scenario_id": scenario_id,
            "block_id": approved_block_id
        }).scalar_one()

        if existing:

            raise ValueError(
                "This session is already selected."
            )

        execute("""
            INSERT INTO scenario_missed_blocks (
                scenario_id,
                approved_block_id
            )
            VALUES (
                :scenario_id,
                :block_id
            )
        """, {
            "scenario_id": scenario_id,
            "block_id": approved_block_id
        })


def remove_missed_block(
    user_id,
    scenario_id,
    approved_block_id
):

    with edit_scenario(user_id, scenario_id):

        result = execute("""
            DELETE FROM scenario_missed_blocks
            WHERE scenario_id = :scenario_id
              AND approved_block_id = :block_id
        """, {
            "scenario_id": scenario_id,
            "block_id": approved_block_id
        })

        if result.rowcount != 1:

            raise ValueError(
                "Simulated missed session not found."
            )


# ========================================
# READ ALL SCENARIO ADJUSTMENTS
# ========================================

def get_adjustments(user_id, scenario_id):

    scenario = get_scenario(
        user_id, scenario_id
    )

    if scenario is None:

        raise ValueError("Scenario not found.")

    tables = {
        "allocation": (
            "scenario_period_adjustments",
            "scenario_id"
        ),
        "availability": (
            "scenario_availability_adjustments",
            "adjustment_id"
        ),
        "workload": (
            "scenario_task_adjustments",
            "task_id"
        ),
        "hypothetical_tasks": (
            "scenario_hypothetical_tasks",
            "hypothetical_task_id"
        ),
        "missed_blocks": (
            "scenario_missed_blocks",
            "approved_block_id"
        )
    }

    result = {"scenario": scenario}

    for key, (table, order) in tables.items():

        result[key] = [

            dict(row)

            for row in execute(
                f"""
                SELECT *
                FROM {table}
                WHERE scenario_id = :scenario_id
                ORDER BY {order}
                """,
                {"scenario_id": scenario_id}
            ).mappings()

        ]

    return result
