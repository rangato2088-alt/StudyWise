import json

from app.extensions import db

from app.models.user_preference import UserPreference

from app.services.planning_period_service import (
    lock_student
)

from app.services.availability_occurrence_service import (
    get_availability_occurrences
)

from app.services.focus_capacity_service import (
    build_focus_capacity_provider
)

from app.services.schedule_proposal_service import (
    generate_schedule_proposal
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now,
    lock_schedule_period,
    save_proposal_block,
    map_risk_reason,
    map_unplaced_reason
)

from app.services.schedule_approval_service import (
    lock_owned_proposal,
    validate_ready_proposal,
    validate_proposal_blocks
)


# ========================================
# LOCK AND PROTECT EXISTING SCHEDULE
# ========================================

def lock_replaceable_version(period_id, now):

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
            "No approved schedule exists."
        )

    blocks = execute("""
        SELECT *
        FROM approved_schedule_blocks
        WHERE version_id = :version_id
        FOR UPDATE
    """, {
        "version_id": version["version_id"]
    }).mappings().all()

    if any(
        block["start_at_utc"] <= now
        for block in blocks
    ):

        raise ValueError(
            "Existing schedule has already started. "
            "Full recovery is required."
        )

    lock_events = execute("""
        SELECT COUNT(*)
        FROM schedule_block_lock_events le
        JOIN approved_schedule_blocks ab
            ON ab.approved_block_id = le.approved_block_id
        WHERE ab.version_id = :version_id
    """, {
        "version_id": version["version_id"]
    }).scalar()

    if lock_events:

        raise ValueError(
            "Schedule has lock history. "
            "Full locked-session recovery is required."
        )

    return version


# ========================================
# GENERATE REPLACEMENT PROPOSAL
# ========================================

def generate_replacement_proposal(
    user_id,
    period_id
):

    try:

        lock_student(user_id)

        period = lock_schedule_period(
            user_id,
            period_id
        )

        now = utc_now()

        version = lock_replaceable_version(
            period_id,
            now
        )

        result = generate_schedule_proposal(
            user_id=user_id,
            period_id=period_id,
            now=now
        )

        if result["input_revision"] != period["input_revision"]:

            raise ValueError(
                "Academic inputs changed."
            )

        if result["scheduled_focus_minutes"] <= 0:

            raise ValueError(
                "No study sessions could be generated."
            )

        preference = UserPreference.query.filter_by(
            user_id=user_id
        ).one()

        provider = build_focus_capacity_provider(

            occurrences=get_availability_occurrences(
                user_id,
                period_id
            ),

            allocation_percent=period["allocation_percent"],

            study_style=preference.study_style,

            temporary_trial=bool(
                preference.temporary_25_5_trial
            ),

            now=now

        )

        summary = {

            key: result[key]

            for key in (

                "selected_strategy",
                "repair_improved",
                "repair_attempts",
                "capacity",
                "risk_counts",
                "pending_task_count",
                "scheduled_focus_minutes",
                "scheduled_break_minutes",
                "unscheduled_focus_minutes",
                "provisional_study_style"

            )

        }

        summary["replaces_version_id"] = (
            version["version_id"]
        )

        summary["correction_reason"] = (
            "Corrected study-style and splitting rules"
        )

        execute("""
            UPDATE schedule_proposals
            SET proposal_status = 'STALE',
                decided_at_utc = :now
            WHERE period_id = :period_id
              AND proposal_status IN ('DRAFT', 'READY')
        """, {
            "period_id": period_id,
            "now": now
        })

        inserted = execute("""
            INSERT INTO schedule_proposals (
                period_id,
                source_input_revision,
                proposal_reason,
                proposal_status,
                summary,
                created_at_utc
            )
            VALUES (
                :period_id,
                :revision,
                'RECOVERY',
                'DRAFT',
                :summary,
                :now
            )
        """, {

            "period_id": period_id,

            "revision": period["input_revision"],

            "summary": json.dumps(
                summary,
                default=str
            ),

            "now": now

        })

        proposal_id = inserted.lastrowid

        for session in result["sessions"]:

            save_proposal_block(

                proposal_id,

                session["task_id"],

                session["kind"],

                "NORMAL",

                session["start_at_utc"],

                session["end_at_utc"]

            )

        for window in provider.reserve_windows:

            save_proposal_block(

                proposal_id,

                None,

                "RESERVE",

                "RESERVE",

                window.start,

                window.end

            )

        for risk in result["deadline_risks"]:

            remaining = result["remaining_minutes"][
                risk.task_id
            ]

            explanation = (
                f"{risk.reason} "
                f"{risk.recommended_action}"
            )[:800]

            if remaining > 0:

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
                        :reason,
                        :explanation
                    )
                """, {

                    "proposal_id": proposal_id,

                    "task_id": risk.task_id,

                    "minutes": remaining,

                    "reason": map_unplaced_reason(risk),

                    "explanation": explanation

                })

            execute("""
                INSERT INTO deadline_risk_evaluations (
                    period_id,
                    task_id,
                    evaluated_at_utc,
                    remaining_minutes,
                    usable_minutes_before_deadline,
                    risk_state,
                    reason_code,
                    explanation
                )
                VALUES (
                    :period_id,
                    :task_id,
                    :now,
                    :remaining,
                    :usable,
                    :state,
                    :reason,
                    :explanation
                )
            """, {

                "period_id": period_id,

                "task_id": risk.task_id,

                "now": now,

                "remaining": risk.required_minutes,

                "usable": provider(risk.deadline),

                "state": (

                    "UNRESOLVED_SEARCH"

                    if risk.warning_level == "UNRESOLVED"

                    else risk.warning_level

                ),

                "reason": map_risk_reason(risk),

                "explanation": explanation

            })

        validate_proposal_blocks(
            proposal_id,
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


# ========================================
# APPROVE REPLACEMENT ATOMICALLY
# ========================================

def approve_replacement_proposal(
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

        if proposal["proposal_reason"] != "RECOVERY":

            raise ValueError(
                "Not a recovery proposal."
            )

        if proposal["scenario_id"] is not None:

            raise ValueError(
                "Scenario proposals are not supported."
            )

        period_id = proposal["period_id"]

        now = utc_now()

        summary = json.loads(
            proposal["summary"] or "{}"
        )

        if summary.get("recovery_workflow") == "FULL_RECOVERY":

            raise ValueError(
                "Use the secure recovery approval service."
            )

        capacity_exists = execute("""
            SELECT COUNT(*)
            FROM capacity_segments
            WHERE period_id = :period_id
        """, {
            "period_id": period_id
        }).scalar()

        if capacity_exists:

            raise ValueError(
                "Capacity-managed schedules require full recovery."
            )

        version = lock_replaceable_version(
            period_id,
            now
        )

        if summary.get("replaces_version_id") != version["version_id"]:

            raise ValueError(
                "The approved schedule has changed."
            )

        validate_proposal_blocks(
            proposal_id,
            now
        )

        next_version = execute("""
            SELECT COALESCE(MAX(version_number), 0) + 1
            FROM approved_schedule_versions
            WHERE period_id = :period_id
        """, {
            "period_id": period_id
        }).scalar()

        # Supersede old version without deleting it.

        execute("""
            UPDATE approved_schedule_versions
            SET superseded_at_utc = :now
            WHERE version_id = :version_id
        """, {

            "now": now,

            "version_id": version["version_id"]

        })

        inserted = execute("""
            INSERT INTO approved_schedule_versions (
                period_id,
                approved_proposal_id,
                version_number,
                approved_at_utc,
                change_summary
            )
            VALUES (
                :period_id,
                :proposal_id,
                :version_number,
                :now,
                :summary
            )
        """, {

            "period_id": period_id,

            "proposal_id": proposal_id,

            "version_number": next_version,

            "now": now,

            "summary": (
                "Corrected study-style and "
                "task splitting rules."
            )

        })

        new_version_id = inserted.lastrowid

        copied = execute("""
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

            "version_id": new_version_id,

            "proposal_id": proposal_id

        })

        expected = execute("""
            SELECT COUNT(*)
            FROM proposal_blocks
            WHERE proposal_id = :proposal_id
        """, {
            "proposal_id": proposal_id
        }).scalar()

        if copied.rowcount != expected:

            raise RuntimeError(
                "Approved block count mismatch."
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
              AND proposal_id != :proposal_id
              AND proposal_status IN ('DRAFT', 'READY')
        """, {

            "period_id": period_id,

            "proposal_id": proposal_id,

            "now": now

        })

        db.session.commit()

        return new_version_id

    except Exception:

        db.session.rollback()

        raise