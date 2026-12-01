from app.services.reviewed_session_service import load_reviewed_block_ids

from app.algorithms.scheduling_engine import (
    ScheduledBlock
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)

from app.services.schedule_lock_service import (
    get_locked_blocks
)

from app.services.recovery_trigger_service import (
    get_recovery_triggers
)


def get_recovery_snapshot(
    user_id,
    period_id,
    now=None
):

    if now is None:

        now = utc_now()

    triggers = get_recovery_triggers(
        user_id,
        period_id,
        now=now
    )

    if triggers is None:

        raise ValueError(
            "Approved schedule not found."
        )

    version = execute("""
        SELECT
            av.version_id,
            av.version_number,
            pp.input_revision,
            pp.period_status
        FROM approved_schedule_versions av
        JOIN planning_periods pp
            ON pp.period_id = av.period_id
        WHERE av.version_id = :version_id
          AND av.superseded_at_utc IS NULL
          AND pp.user_id = :user_id
    """, {

        "version_id": triggers["version_id"],

        "user_id": user_id

    }).mappings().one_or_none()

    if version is None:

        raise ValueError(
            "Approved schedule has changed."
        )

    if version["period_status"] == "CLOSED":

        raise ValueError(
            "Planning period is closed."
        )

    records = execute("""
        SELECT
            ab.*,
            EXISTS (
                SELECT 1
                FROM work_sessions ws
                WHERE ws.approved_block_id =
                      ab.approved_block_id
            ) AS has_activity
        FROM approved_schedule_blocks ab
        WHERE ab.version_id = :version_id
        ORDER BY
            ab.start_at_utc,
            ab.approved_block_id
    """, {

        "version_id": version["version_id"]

    }).mappings().all()

    reviewed_ids = load_reviewed_block_ids(execute, version["version_id"], now)

    locked_ids = {

        record["approved_block_id"]

        for record in get_locked_blocks(
            user_id,
            period_id
        )

    }

    assessments = {

        record["approved_block_id"]: record

        for record in triggers["assessments"]

    }

    historical = []

    future = []

    retained = []

    locked = []

    obsolete = []

    used_future = []

    reserve_placeholders = []

    future_reserve_bookings = []

    ongoing = []

    conflicts = []

    for record in records:

        block_id = record["approved_block_id"]

        block = ScheduledBlock(

            kind=record["block_kind"],

            start=record["start_at_utc"],

            end=record["end_at_utc"],

            task_id=record["task_id"]

        )

        assessment = assessments.get(
            block_id, {}
        )

        item = {

            "approved_block_id": block_id,

            "block": block,

            "capacity_kind": (
                record["original_capacity_kind"]
            ),

            "is_locked": block_id in locked_ids,

            "has_activity": bool(
                record["has_activity"]
            ),

            "activity_reviewed": block_id in reviewed_ids,

            "status": assessment.get("status")

        }

        # Historical blocks stay in their
        # original approved schedule version.

        if block.end <= now:

            historical.append(item)

            continue

        if block.start <= now:

            ongoing.append(item)

            continue

        if block.kind == "RESERVE":

            reserve_placeholders.append(item)

            continue

        future.append(item)

        # A future block may already have been
        # used by an early-start study timer.

        if item["has_activity"]:

            used_future.append(item)

            if item["is_locked"]:

                conflicts.append(item)

            continue

        if item["status"] == "NO_LONGER_REQUIRED":

            obsolete.append(item)

            if item["is_locked"]:

                conflicts.append(item)

            continue

        # Keep reserve provenance separate.
        # Do not treat existing reserve bookings
        # as unused ordinary availability.

        if item["capacity_kind"] == "RESERVE":

            future_reserve_bookings.append(item)

            continue

        retained.append(item)

        if item["is_locked"]:

            locked.append(item)

    # Check study activity beyond the currently
    # approved calendar, including unlinked timers.

    pending_activity = execute("""
        SELECT COUNT(*)
        FROM work_sessions ws
        JOIN executable_tasks et
            ON et.task_id = ws.task_id
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE mt.user_id = :user_id
          AND ws.session_state IN (
              'STARTED',
              'PAUSED',
              'REVIEW_REQUIRED'
          )
    """, {

        "user_id": user_id

    }).scalar()

    blockers = []

    if pending_activity:

        blockers.append(
            "PENDING_STUDY_ACTIVITY"
        )

    if any(not item["activity_reviewed"] for item in used_future):
        blockers.append("FUTURE_STUDY_ACTIVITY_REVIEW_REQUIRED")

    if ongoing:

        blockers.append(
            "CURRENT_CALENDAR_WINDOW"
        )

    if conflicts:

        blockers.append(
            "PROTECTED_BLOCK_CONFLICT"
        )

    if future_reserve_bookings:

        blockers.append(
            "EXISTING_RESERVE_RECONCILIATION"
        )

    if triggers["review_required_count"]:

        blockers.append(
            "CALENDAR_ACTIVITY_REVIEW_REQUIRED"
        )

    return {

        "user_id": user_id,

        "period_id": period_id,

        "version_id": version["version_id"],

        "version_number": version["version_number"],

        "input_revision": version["input_revision"],

        "snapshot_time": now,

        "triggers": triggers,

        "historical": historical,

        "future": future,

        "retained": retained,

        "locked": locked,

        "obsolete": obsolete,

        "used_future": used_future,

        "ongoing": ongoing,

        "conflicts": conflicts,

        "reserve_placeholders": reserve_placeholders,

        "future_reserve_bookings": (
            future_reserve_bookings
        ),

        "pending_activity_count": pending_activity,

        "blockers": blockers,

        "can_generate_recovery": (

            triggers["needs_recovery"]

            and not blockers

        )

    }
