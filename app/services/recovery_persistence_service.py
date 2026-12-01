from app.services.recovery_deadline_risk_service import (
    save_recovery_risk_evaluations
)


import json

from app.extensions import db

from app.services.planning_period_service import (
    lock_student
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now,
    lock_schedule_period,
    save_proposal_block
)

from app.services.recovery_snapshot_service import (
    get_recovery_snapshot
)

from app.services.recovery_orchestration_service import (
    generate_recovery_preview
)

from app.algorithms.reserve_capacity_ledger import (
    ReserveCapacityLedger
)


def block_key(block):

    return (
        block.kind,
        block.task_id,
        block.start,
        block.end
    )


def row_key(row):

    return (
        row["block_kind"],
        row["task_id"],
        row["start_at_utc"],
        row["end_at_utc"]
    )


# ========================================
# LOCK ACTIVE APPROVED SCHEDULE
# ========================================

def lock_active_version(period_id):

    version = execute("""
        SELECT *
        FROM approved_schedule_versions
        WHERE period_id = :period_id
          AND superseded_at_utc IS NULL
        FOR UPDATE
    """, {

        "period_id": period_id

    }).mappings().one_or_none()

    if version is None:

        raise ValueError(
            "No active approved schedule exists."
        )

    return version


# ========================================
# BUILD RECOVERY PROPOSAL SUMMARY
# ========================================

def build_summary(preview):

    capacity = preview["capacity"]

    return {

        "recovery_workflow": "FULL_RECOVERY",
        **({key: preview[key] for key in (
            "restore_version_id", "restore_version_number", "restore_strategy",
            "restore_candidate_blocks", "restore_matched_blocks"
        )} if preview["proposal_reason"] == "RESTORE" else {}),

        "risk_counts": preview["risk_counts"],

        "deadline_risks": preview["deadline_risks"],

        "replaces_version_id": (
            preview["base_version_id"]
        ),

        "selected_strategy": (
            preview["selected_strategy"]
        ),

        "repair_improved": (
            preview["repair_improved"]
        ),

        "repair_attempts": (
            preview["repair_attempts"]
        ),

        "scheduled_focus_minutes": (
            preview["scheduled_focus_minutes"]
        ),

        "scheduled_break_minutes": (
            preview["scheduled_break_minutes"]
        ),

        "unscheduled_focus_minutes": (
            preview["unscheduled_focus_minutes"]
        ),

        "reserve_consumed_minutes": (
            preview["reserve_consumed_minutes"]
        ),

        "additional_reserve_minutes": (
            preview["additional_reserve_minutes"]
        ),

        "remaining_reserve_minutes": (
            preview["remaining_reserve_minutes"]
        ),

        "change_counts": preview["change_counts"],

        "historical_block_count": len(
            preview["historical_blocks"]
        ),

        "capacity": {

            "normal_minutes": capacity.normal_minutes,

            "reserve_minutes": capacity.reserve_minutes,

            "total_available_minutes": (
                capacity.normal_minutes
                + capacity.reserve_minutes
            )

        },

        "new_availability_minutes": (
            preview["new_availability_minutes"]
        ),

        "removed_availability_minutes": (
            preview["removed_availability_minutes"]
        )

    }


# ========================================
# SAVE FUTURE CALENDAR BLOCKS
# ========================================

def save_recovery_blocks(
    proposal_id,
    preview,
    now
):

    blocks = preview["schedule"].blocks

    provenance = preview["block_provenance"]

    if tuple(
        block for block, _ in provenance
    ) != tuple(blocks):

        raise ValueError(
            "Recovery capacity provenance mismatch."
        )

    ledger = ReserveCapacityLedger(

        preview["capacity"].reserve_windows

    )

    for block, capacity_kind in provenance:

        if ledger.classify(block) != capacity_kind:

            raise ValueError(
                "Invalid recovery capacity classification."
            )

        save_proposal_block(

            proposal_id,

            block.task_id,

            block.kind,

            capacity_kind,

            block.start,

            block.end

        )

    # Store only genuinely unused future reserve.
    # Do not create placeholders over booked sessions.

    reserve_status = ledger.calculate(

        occupied_blocks=blocks,

        now=now

    )

    for interval in reserve_status.free_intervals:

        save_proposal_block(

            proposal_id,

            None,

            "RESERVE",

            "RESERVE",

            interval.start,

            interval.end

        )

    if reserve_status.remaining_reserve_minutes != (
        preview["remaining_reserve_minutes"]
    ):

        raise ValueError(
            "Remaining reserve accounting mismatch."
        )


# ========================================
# SAVE CALENDAR CHANGE ITEMS
# ========================================

def save_recovery_changes(
    proposal_id,
    snapshot,
    preview
):

    old_ids = {

        block_key(item["block"]):

        item["approved_block_id"]

        for item in snapshot["future"]

    }

    records = execute("""
        SELECT *
        FROM proposal_blocks
        WHERE proposal_id = :proposal_id
          AND block_kind IN ('STUDY', 'BREAK')
    """, {

        "proposal_id": proposal_id

    }).mappings().all()

    new_ids = {

        row_key(row): row["proposal_block_id"]

        for row in records

    }

    if len(new_ids) != len(records):

        raise ValueError(
            "Duplicate proposed calendar blocks."
        )

    if len(old_ids) != len(snapshot["future"]):

        raise ValueError(
            "Duplicate existing calendar blocks."
        )

    for change in preview["changes"]:

        old_id = None

        new_id = None

        if change.old_block is not None:

            old_id = old_ids.get(
                block_key(change.old_block)
            )

            if old_id is None:

                raise ValueError(
                    "Original change block not found."
                )

        if change.new_block is not None:

            new_id = new_ids.get(
                block_key(change.new_block)
            )

            if new_id is None:

                raise ValueError(
                    "Proposed change block not found."
                )

        execute("""
            INSERT INTO proposal_change_items (
                proposal_id,
                old_block_id,
                new_proposal_block_id,
                change_kind,
                reason
            )
            VALUES (
                :proposal_id,
                :old_id,
                :new_id,
                :kind,
                :reason
            )
        """, {

            "proposal_id": proposal_id,

            "old_id": old_id,

            "new_id": new_id,

            "kind": change.change_kind,

            "reason": str(change.reason)[:600]

        })


# ========================================
# SAVE UNALLOCATED WORKLOAD
# ========================================

def save_recovery_unplaced_tasks(
    proposal_id,
    preview
):

    risks_by_task = {
        risk["task_id"]: risk
        for risk in preview["deadline_risks"]
    }

    for task_id, minutes in (
        preview["schedule"].remaining_minutes.items()
    ):

        if minutes <= 0:
            continue

        risk = risks_by_task.get(task_id)

        if risk is None:
            raise ValueError(
                "Missing deadline risk evidence for "
                f"unallocated task {task_id}."
            )

        explanation = (
            risk["reason"]
            + " "
            + risk["recommended_action"]
        )[:800]

        execute("""
            INSERT INTO proposal_unplaced_tasks (
                proposal_id,
                task_id,
                unplaced_minutes,
                reason_code,
                explanation
            )
            VALUES (
                :proposal_id,
                :task_id,
                :minutes,
                :reason_code,
                :explanation
            )
        """, {
            "proposal_id": proposal_id,
            "task_id": task_id,
            "minutes": minutes,
            "reason_code": risk["unplaced_reason_code"],
            "explanation": explanation
        })


# ========================================
# VALIDATE SAVED FUTURE CALENDAR
# ========================================

def validate_saved_recovery(
    proposal_id,
    preview,
    now
):

    records = execute("""
        SELECT *
        FROM proposal_blocks
        WHERE proposal_id = :proposal_id
        ORDER BY start_at_utc, proposal_block_id
    """, {

        "proposal_id": proposal_id

    }).mappings().all()

    previous_end = None

    focus = 0

    breaks = 0

    reserve = 0

    for row in records:

        start = row["start_at_utc"]

        end = row["end_at_utc"]

        seconds = (
            end - start
        ).total_seconds()

        if start < now:

            raise ValueError(
                "Recovery contains elapsed blocks."
            )

        if seconds <= 0 or seconds % 60:

            raise ValueError(
                "Invalid recovery block duration."
            )

        if (
            previous_end is not None
            and start < previous_end
        ):

            raise ValueError(
                "Overlapping recovery blocks."
            )

        previous_end = end

        minutes = int(seconds // 60)

        if row["block_kind"] == "STUDY":

            focus += minutes

        elif row["block_kind"] == "BREAK":

            breaks += minutes

        elif row["block_kind"] == "RESERVE":

            reserve += minutes

        else:

            raise ValueError(
                "Unknown recovery block kind."
            )

    if focus != preview["scheduled_focus_minutes"]:

        raise ValueError(
            "Saved recovery focus total mismatch."
        )

    if breaks != preview["scheduled_break_minutes"]:

        raise ValueError(
            "Saved recovery break total mismatch."
        )

    if reserve != preview["remaining_reserve_minutes"]:

        raise ValueError(
            "Saved remaining reserve mismatch."
        )

    # A recovery with no future study sessions
    # is valid when tasks are completed or no
    # usable capacity remains.


# ========================================
# GENERATE AND PERSIST RECOVERY
# ========================================

def generate_and_save_recovery_proposal(
    user_id,
    period_id,
    restore_version_id=None
):

    try:

        lock_student(user_id)

        period = lock_schedule_period(

            user_id,

            period_id

        )

        version = lock_active_version(
            period_id
        )

        now = utc_now()

        snapshot = get_recovery_snapshot(

            user_id,

            period_id,

            now=now

        )

        preview = generate_recovery_preview(
            user_id, period_id, now=now,
            **({"restore_version_id": restore_version_id}
               if restore_version_id is not None else {})
        )

        if preview["input_revision"] != (
            period["input_revision"]
        ):

            raise ValueError(
                "Academic inputs changed."
            )

        if preview["base_version_id"] != (
            version["version_id"]
        ):

            raise ValueError(
                "The approved schedule has changed."
            )

        summary = build_summary(
            preview
        )

        # Invalidate only competing recovery proposals.

        execute("""
            UPDATE schedule_proposals
            SET proposal_status = 'STALE',
                decided_at_utc = :now
            WHERE period_id = :period_id
              AND proposal_reason IN ('RECOVERY', 'RESTORE')
              AND scenario_id IS NULL
              AND proposal_status IN ('DRAFT', 'READY')
        """, {

            "period_id": period_id,

            "now": now

        })

        inserted = execute("""
            INSERT INTO schedule_proposals (
                period_id,
                scenario_id,
                source_input_revision,
                proposal_reason,
                proposal_status,
                summary,
                created_at_utc
            )
            VALUES (
                :period_id,
                NULL,
                :revision,
                :proposal_reason,
                'DRAFT',
                :summary,
                :now
            )
        """, {

            "period_id": period_id,

            "revision": period["input_revision"],
            "proposal_reason": preview["proposal_reason"],

            "summary": json.dumps(
                summary,
                default=str
            ),

            "now": now

        })

        proposal_id = inserted.lastrowid

        save_recovery_blocks(

            proposal_id,

            preview,

            now

        )

        save_recovery_changes(

            proposal_id,

            snapshot,

            preview

        )

        save_recovery_unplaced_tasks(

            proposal_id,

            preview

        )

        save_recovery_risk_evaluations(
            period_id,
            preview,
            now
        )

        validate_saved_recovery(

            proposal_id,

            preview,

            now

        )

        execute("""
            UPDATE schedule_proposals
            SET proposal_status = 'READY'
            WHERE proposal_id = :proposal_id
        """, {

            "proposal_id": proposal_id

        })

        db.session.commit()

        return proposal_id

    except Exception:

        db.session.rollback()

        raise
