
from app.extensions import db

from app.services.planning_period_service import (
    lock_student
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)


def get_owned_block(
    user_id,
    approved_block_id,
    lock=False
):

    query = """
        SELECT
            ab.*,
            av.period_id,
            av.superseded_at_utc,
            pp.period_status,
            pp.user_id
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        JOIN planning_periods pp
            ON pp.period_id = av.period_id
        WHERE ab.approved_block_id = :block_id
          AND pp.user_id = :user_id
    """

    if lock:

        query += " FOR UPDATE"

    record = execute(query, {

        "block_id": approved_block_id,

        "user_id": user_id

    }).mappings().one_or_none()

    if record is None:

        raise ValueError(
            "Approved calendar block not found."
        )

    return dict(record)


def get_latest_lock_event(approved_block_id):

    record = execute("""
        SELECT *
        FROM schedule_block_lock_events
        WHERE approved_block_id = :block_id
        ORDER BY
            event_at_utc DESC,
            lock_event_id DESC
        LIMIT 1
    """, {

        "block_id": approved_block_id

    }).mappings().one_or_none()

    return dict(record) if record else None


def get_block_lock_status(
    user_id,
    approved_block_id
):

    block = get_owned_block(
        user_id,
        approved_block_id
    )

    event = get_latest_lock_event(
        approved_block_id
    )

    return {

        "approved_block_id": approved_block_id,

        "period_id": block["period_id"],

        "is_locked": (
            event is not None
            and event["event_kind"] == "LOCK"
        ),

        "latest_event": event

    }


def get_locked_blocks(
    user_id,
    period_id
):

    records = execute("""
        SELECT
            ab.*,
            le.lock_event_id,
            le.event_at_utc AS locked_at_utc,
            le.note AS lock_note
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        JOIN planning_periods pp
            ON pp.period_id = av.period_id
        JOIN schedule_block_lock_events le
            ON le.approved_block_id =
                ab.approved_block_id
        WHERE pp.user_id = :user_id
          AND pp.period_id = :period_id
          AND av.superseded_at_utc IS NULL
          AND le.event_kind = 'LOCK'
          AND NOT EXISTS (
              SELECT 1
              FROM schedule_block_lock_events newer
              WHERE newer.approved_block_id =
                    le.approved_block_id
                AND (
                    newer.event_at_utc >
                        le.event_at_utc
                    OR (
                        newer.event_at_utc =
                            le.event_at_utc
                        AND newer.lock_event_id >
                            le.lock_event_id
                    )
                )
          )
        ORDER BY ab.start_at_utc
    """, {

        "user_id": user_id,

        "period_id": period_id

    }).mappings().all()

    return [dict(record) for record in records]


def get_lock_history(
    user_id,
    approved_block_id
):

    get_owned_block(
        user_id,
        approved_block_id
    )

    records = execute("""
        SELECT *
        FROM schedule_block_lock_events
        WHERE approved_block_id = :block_id
        ORDER BY
            event_at_utc DESC,
            lock_event_id DESC
    """, {

        "block_id": approved_block_id

    }).mappings().all()

    return [dict(record) for record in records]


def change_block_lock(
    user_id,
    approved_block_id,
    event_kind,
    note=None
):

    try:

        if event_kind not in ("LOCK", "UNLOCK"):

            raise ValueError(
                "Invalid lock action."
            )

        if note is not None:

            if not isinstance(note, str):

                raise ValueError(
                    "Lock note must be text."
                )

            note = note.strip() or None

            if note and len(note) > 500:

                raise ValueError(
                    "Lock note cannot exceed "
                    "500 characters."
                )

        # Serialize changes for the same student.

        lock_student(user_id)

        block = get_owned_block(
            user_id,
            approved_block_id,
            lock=True
        )

        now = utc_now()

        if block["superseded_at_utc"] is not None:

            raise ValueError(
                "Historical schedule versions "
                "cannot be modified."
            )

        if block["period_status"] == "CLOSED":

            raise ValueError(
                "This planning period is closed."
            )

        if block["block_kind"] != "STUDY":

            raise ValueError(
                "Only study sessions can be locked."
            )

        if block["start_at_utc"] <= now:

            raise ValueError(
                "Past or started calendar sessions "
                "cannot be modified."
            )

        # A future calendar block may already have
        # been used by an early-start study timer.

        session_count = execute("""
            SELECT COUNT(*)
            FROM work_sessions
            WHERE approved_block_id = :block_id
        """, {

            "block_id": approved_block_id

        }).scalar()

        if session_count:

            raise ValueError(
                "This calendar session already "
                "has recorded study activity."
            )

        if event_kind == "LOCK":

            remaining = execute("""
                SELECT et.remaining_focus_minutes
                FROM executable_tasks et
                JOIN main_tasks mt
                    ON mt.main_task_id =
                        et.main_task_id
                WHERE et.task_id = :task_id
                  AND mt.user_id = :user_id
                  AND mt.deleted_at_utc IS NULL
                  AND et.progress_state <> 'COMPLETED'
            """, {

                "task_id": block["task_id"],

                "user_id": user_id

            }).scalar_one_or_none()

            if remaining is None or remaining <= 0:

                raise ValueError(
                    "This task no longer requires "
                    "a study session."
                )

        previous = get_latest_lock_event(
            approved_block_id
        )

        is_locked = (
            previous is not None
            and previous["event_kind"] == "LOCK"
        )

        if event_kind == "LOCK" and is_locked:

            raise ValueError(
                "This session is already locked."
            )

        if event_kind == "UNLOCK" and not is_locked:

            raise ValueError(
                "This session is not locked."
            )

        # Append the event without deleting
        # any previous lock history.

        result = execute("""
            INSERT INTO schedule_block_lock_events (
                approved_block_id,
                event_kind,
                event_at_utc,
                note
            )
            VALUES (
                :block_id,
                :event_kind,
                :now,
                :note
            )
        """, {

            "block_id": approved_block_id,

            "event_kind": event_kind,

            "now": now,

            "note": note

        })

        event_id = result.lastrowid

        # Existing pending proposals may no longer
        # respect the latest protection decisions.

        execute("""
            UPDATE schedule_proposals
            SET proposal_status = 'STALE',
                decided_at_utc = :now
            WHERE period_id = :period_id
              AND proposal_status IN ('DRAFT', 'READY')
        """, {

            "period_id": block["period_id"],

            "now": now

        })

        db.session.commit()

        return {

            "lock_event_id": event_id,

            "approved_block_id": approved_block_id,

            "period_id": block["period_id"],

            "is_locked": event_kind == "LOCK",

            "event_kind": event_kind

        }

    except Exception:

        db.session.rollback()

        raise


def lock_schedule_block(
    user_id,
    approved_block_id,
    note=None
):

    return change_block_lock(

        user_id,

        approved_block_id,

        "LOCK",

        note

    )


def unlock_schedule_block(
    user_id,
    approved_block_id,
    note=None
):

    return change_block_lock(

        user_id,

        approved_block_id,

        "UNLOCK",

        note

    )
