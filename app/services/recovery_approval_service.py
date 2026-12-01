from app.services.historical_capacity_service import settle_historical_reservations


import json

from uuid import uuid5, NAMESPACE_URL
from collections import Counter

from app.extensions import db

from app.services.schedule_approval_service import (
    lock_owned_proposal,
    validate_ready_proposal
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)

from app.services.recovery_persistence_service import (
    lock_active_version
)

from app.services.recovery_orchestration_service import (
    generate_recovery_preview,
    validate_recovery_snapshot
)

from app.services.recovery_snapshot_service import (
    get_recovery_snapshot
)

from app.services.capacity_accounting_service import (
    record_approved_capacity_reservations,
    stage_new_recovery_capacity
)

from app.services.schedule_lock_service import (
    get_latest_lock_event
)

from app.algorithms.reserve_capacity_ledger import (
    ReserveCapacityLedger
)


# ========================================
# CALENDAR BLOCK IDENTITY
# ========================================

def database_block_key(block):

    return (
        block["block_kind"],
        block["task_id"],
        block["start_at_utc"],
        block["end_at_utc"],
        block["original_capacity_kind"]
    )


def scheduled_block_key(block, capacity_kind):

    return (
        block.kind,
        block.task_id,
        block.start,
        block.end,
        capacity_kind
    )


# ========================================
# VALIDATE SAVED RECOVERY PROPOSAL
# ========================================

def validate_recovery_proposal(
    proposal,
    preview,
    now
):

    records = execute("""
        SELECT *
        FROM proposal_blocks
        WHERE proposal_id = :proposal_id
        ORDER BY start_at_utc, proposal_block_id
        FOR UPDATE
    """, {
        "proposal_id": proposal["proposal_id"]
    }).mappings().all()

    previous_end = None

    for row in records:

        start = row["start_at_utc"]

        end = row["end_at_utc"]

        seconds = (end - start).total_seconds()

        if start < now:

            raise ValueError(
                "Recovery proposal contains expired blocks. "
                "Generate a fresh recovery proposal."
            )

        if seconds <= 0 or seconds % 60:

            raise ValueError(
                "Invalid recovery block duration."
            )

        if previous_end is not None and start < previous_end:

            raise ValueError(
                "Overlapping recovery blocks."
            )

        previous_end = end

    expected = [

        scheduled_block_key(block, capacity_kind)

        for block, capacity_kind
        in preview["block_provenance"]

    ]

    ledger = ReserveCapacityLedger(
        preview["capacity"].reserve_windows
    )

    reserve = ledger.calculate(
        occupied_blocks=preview["schedule"].blocks,
        now=now
    )

    expected.extend(

        (
            "RESERVE",
            None,
            interval.start,
            interval.end,
            "RESERVE"
        )

        for interval in reserve.free_intervals

    )

    actual = [
        database_block_key(row)
        for row in records
    ]

    if Counter(expected) != Counter(actual):

        raise ValueError(
            "Recovery conditions have changed. "
            "Generate a fresh recovery proposal."
        )

    return records


# ========================================
# VALIDATE STUDENT LOCKS
# ========================================

def validate_locked_sessions(snapshot, records):

    proposed = {
        database_block_key(row)
        for row in records
    }

    for item in snapshot["future"]:

        if not item["is_locked"]:
            continue

        key = scheduled_block_key(
            item["block"],
            item["capacity_kind"]
        )

        if key not in proposed:

            raise ValueError(
                "Recovery would remove or move "
                "a student-locked session."
            )


# ========================================
# RELEASE OLD FUTURE RESERVATIONS
# ========================================

def release_future_reservations(snapshot, now):

    released = 0

    for item in snapshot["future"]:

        block_id = item["approved_block_id"]

        block = item["block"]

        if block.start <= now:
            raise ValueError("Cannot release elapsed or ongoing capacity as future time.")

        if item["has_activity"] and not item.get("activity_reviewed", False):

            raise ValueError(
                "A future session already has study activity. "
                "Capacity reconciliation is required."
            )

        if item["has_activity"] and item.get("is_locked"):
            raise ValueError("Previously used future session conflicts with a student lock.")

        events = execute("""
            SELECT le.*, cs.period_id, cs.initial_capacity_kind,
                   cs.start_at_utc AS segment_start, cs.end_at_utc AS segment_end
            FROM capacity_ledger_events le
            JOIN capacity_segments cs ON cs.capacity_segment_id = le.capacity_segment_id
            WHERE le.approved_block_id = :block_id
            ORDER BY le.ledger_event_id
            FOR UPDATE
        """, {
            "block_id": block_id
        }).mappings().all()

        if (
            len(events) != 1
            or events[0]["event_kind"] != "RESERVED"
        ):

            raise ValueError(
                "Existing capacity reservation "
                "requires reconciliation."
            )

        reservation = events[0]

        if (reservation["affected_minutes"] != block.minutes
                or reservation["period_id"] != snapshot["period_id"]
                or reservation["initial_capacity_kind"] != item["capacity_kind"]
                or reservation["segment_start"] > block.start
                or reservation["segment_end"] < block.end):

            raise ValueError(
                "Existing reservation duration or provenance mismatch."
            )

        event_key = str(uuid5(

            NAMESPACE_URL,

            "studywise:capacity:released:"
            f"{reservation['capacity_segment_id']}:"
            f"{block_id}"

        ))

        execute("""
            INSERT INTO capacity_ledger_events (
                capacity_segment_id,
                approved_block_id,
                event_key,
                event_kind,
                affected_minutes,
                occurred_at_utc,
                reason
            )
            VALUES (
                :segment_id,
                :block_id,
                :event_key,
                'RELEASED',
                :minutes,
                :now,
                :reason
            )
        """, {

            "segment_id": reservation[
                "capacity_segment_id"
            ],

            "block_id": block_id,

            "event_key": event_key,

            "minutes": block.minutes,

            "now": now,

            "reason": (
                "Verified early study occurred before the reserved time; "
                "unused future reservation released during recovery."
                if item["has_activity"] else
                "Future reservation released during approved schedule recovery."
            )

        })

        released += block.minutes

    return released


# ========================================
# CREATE NEW APPROVED VERSION
# ========================================

def create_recovered_version(
    period_id,
    proposal_id,
    old_version,
    now,
    change_summary="Intelligent schedule recovery approved."
):

    latest = execute("""
        SELECT COALESCE(MAX(version_number), 0)
        FROM approved_schedule_versions
        WHERE period_id = :period_id
    """, {
        "period_id": period_id
    }).scalar_one()

    # Supersede first because the database allows
    # only one active version for each period.

    execute("""
        UPDATE approved_schedule_versions
        SET superseded_at_utc = :now
        WHERE version_id = :version_id
          AND superseded_at_utc IS NULL
    """, {

        "now": now,

        "version_id": old_version["version_id"]

    })

    inserted = execute("""
        INSERT INTO approved_schedule_versions (
            period_id,
            approved_proposal_id,
            version_number,
            approved_at_utc,
            superseded_at_utc,
            change_summary
        )
        VALUES (
            :period_id,
            :proposal_id,
            :version_number,
            :now,
            NULL,
            :summary
        )
    """, {

        "period_id": period_id,

        "proposal_id": proposal_id,

        "version_number": latest + 1,

        "now": now,

        "summary": change_summary

    })

    return inserted.lastrowid


# ========================================
# COPY PROPOSED CALENDAR
# ========================================

def copy_recovery_blocks(
    proposal_id,
    version_id,
    expected_count
):

    execute("""
        INSERT INTO approved_schedule_blocks (
            version_id,
            source_proposal_block_id,
            task_id,
            block_kind,
            original_capacity_kind,
            start_at_utc,
            end_at_utc
        )
        SELECT
            :version_id,
            proposal_block_id,
            task_id,
            block_kind,
            original_capacity_kind,
            start_at_utc,
            end_at_utc
        FROM proposal_blocks
        WHERE proposal_id = :proposal_id
    """, {

        "version_id": version_id,

        "proposal_id": proposal_id

    })

    records = execute("""
        SELECT *
        FROM approved_schedule_blocks
        WHERE version_id = :version_id
        ORDER BY start_at_utc, approved_block_id
    """, {

        "version_id": version_id

    }).mappings().all()

    if len(records) != expected_count:

        raise RuntimeError(
            "Recovered calendar block count mismatch."
        )

    return records


# ========================================
# TRANSFER STUDENT LOCKS
# ========================================

def transfer_student_locks(
    snapshot,
    new_records,
    now
):

    new_by_key = {

        database_block_key(row): row

        for row in new_records

    }

    transferred = 0

    for item in snapshot["future"]:

        if not item["is_locked"]:
            continue

        key = scheduled_block_key(

            item["block"],

            item["capacity_kind"]

        )

        new_block = new_by_key.get(key)

        if new_block is None:

            raise ValueError(
                "Locked session missing from recovered calendar."
            )

        previous_event = get_latest_lock_event(
            item["approved_block_id"]
        )

        if (
            previous_event is None
            or previous_event["event_kind"] != "LOCK"
        ):

            raise ValueError(
                "Student lock state has changed."
            )

        execute("""
            INSERT INTO schedule_block_lock_events (
                approved_block_id,
                event_kind,
                event_at_utc,
                note
            )
            VALUES (
                :block_id,
                'LOCK',
                :now,
                :note
            )
        """, {

            "block_id": new_block["approved_block_id"],

            "now": now,

            "note": previous_event["note"]

        })

        transferred += 1

    return transferred


# ========================================
# APPROVE INTELLIGENT RECOVERY
# ========================================

def approve_recovery_proposal(
    user_id,
    proposal_id
):

    try:

        period, proposal = lock_owned_proposal(
            user_id,
            proposal_id
        )

        validate_ready_proposal(
            period,
            proposal
        )

        summary = json.loads(
            proposal["summary"] or "{}"
        )

        if (

            proposal["proposal_reason"] not in ("RECOVERY", "RESTORE")

            or proposal["scenario_id"] is not None

            or summary.get("recovery_workflow")
                != "FULL_RECOVERY"

        ):

            raise ValueError(
                "This is not a full recovery proposal."
            )

        period_id = period["period_id"]

        version = lock_active_version(
            period_id
        )

        if summary.get("replaces_version_id") != (
            version["version_id"]
        ):

            raise ValueError(
                "The approved calendar has changed."
            )

        now = utc_now()

        snapshot = get_recovery_snapshot(

            user_id,

            period_id,

            now=now

        )

        restore_version_id = None
        if proposal["proposal_reason"] == "RESTORE":
            from app.services.schedule_restore_service import validate_restore_snapshot
            validate_restore_snapshot(snapshot)
            restore_version_id = summary.get("restore_version_id")
            if type(restore_version_id) is not int:
                raise ValueError("Invalid restoration source version.")
        else:
            validate_recovery_snapshot(snapshot)

        # Reviewed early sessions remain in the old version with their logs.
        # Their wholly future reservations are released below, transactionally.
        preview = generate_recovery_preview(
            user_id, period_id, now=now,
            **({"restore_version_id": restore_version_id}
               if restore_version_id is not None else {})
        )

        records = validate_recovery_proposal(

            proposal,

            preview,

            now

        )

        validate_locked_sessions(
            snapshot,
            records
        )

        settle_historical_reservations(snapshot, now)

        release_future_reservations(
            snapshot,
            now
        )

        stage_new_recovery_capacity(user_id, period_id, preview["capacity"])

        version_id = create_recovered_version(
            period_id, proposal_id, version, now,
            change_summary=(
                f"Restored version {preview['restore_version_number']} with current constraints."
                if restore_version_id is not None else
                "Intelligent schedule recovery approved."
            )
        )

        new_records = copy_recovery_blocks(

            proposal_id,

            version_id,

            len(records)

        )

        transfer_student_locks(

            snapshot,

            new_records,

            now

        )

        record_approved_capacity_reservations(

            user_id,

            period_id,

            version_id

        )

        execute("""
            UPDATE schedule_proposals
            SET proposal_status = 'APPROVED',
                decided_at_utc = :now
            WHERE proposal_id = :proposal_id
        """, {

            "proposal_id": proposal_id,

            "now": now

        })

        execute("""
            UPDATE schedule_proposals
            SET proposal_status = 'STALE',
                decided_at_utc = :now
            WHERE period_id = :period_id
              AND proposal_id <> :proposal_id
              AND proposal_status IN ('DRAFT', 'READY')
        """, {

            "period_id": period_id,

            "proposal_id": proposal_id,

            "now": now

        })

        db.session.commit()

        return version_id

    except Exception:

        db.session.rollback()

        raise
