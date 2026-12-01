
import json

from datetime import datetime, timezone

from sqlalchemy import text

from app.extensions import db

from app.models.user_preference import UserPreference

from app.services.planning_period_service import (
    lock_student
)

from app.services.schedule_proposal_service import (
    generate_schedule_proposal
)

from app.services.availability_occurrence_service import (
    get_availability_occurrences
)

from app.services.focus_capacity_service import (
    build_focus_capacity_provider
)


# ========================================
# UTC TIMESTAMP
# ========================================

def utc_now():

    now = datetime.now(timezone.utc).replace(
        tzinfo=None
    )

    return now.replace(
        microsecond=(now.microsecond // 1000) * 1000
    )


# ========================================
# DATABASE QUERY HELPER
# ========================================

def execute(sql, parameters=None):

    return db.session.execute(
        text(sql),
        parameters or {}
    )


# ========================================
# LOCK OWNED PLANNING PERIOD
# ========================================

def lock_schedule_period(user_id, period_id):

    period = execute(
        """
        SELECT *
        FROM planning_periods
        WHERE period_id = :period_id
          AND user_id = :user_id
        FOR UPDATE
        """,
        {
            "period_id": period_id,
            "user_id": user_id
        }
    ).mappings().first()

    if period is None:

        raise ValueError(
            "Planning period not found."
        )

    if period["period_status"] == "CLOSED":

        raise ValueError(
            "Closed planning periods cannot be scheduled."
        )

    return period


# ========================================
# MAP DEADLINE RISK REASONS
# ========================================

def map_risk_reason(risk):

    reason = risk.reason.lower()

    if risk.warning_level == "ON_TRACK":

        return "NONE"

    if risk.warning_level == "OVERDUE":

        return "INSUFFICIENT_TIME"

    if "prerequisite" in reason:

        return "DEPENDENCY"

    if "continuous" in reason:

        return "CONTINUOUS_SLOT"

    if "insufficient" in reason:

        return "INSUFFICIENT_TIME"

    return "HEURISTIC_SEARCH"


def map_unplaced_reason(risk):

    reason = map_risk_reason(risk)

    mapping = {

        "INSUFFICIENT_TIME": "CAPACITY",

        "CONTINUOUS_SLOT": "CONTINUOUS_SLOT",

        "DEPENDENCY": "DEPENDENCY",

        "LOCK": "LOCK",

        "HEURISTIC_SEARCH": "SEARCH_UNRESOLVED",

        "NONE": "OTHER"

    }

    return mapping.get(reason, "OTHER")


# ========================================
# SAVE PROPOSAL BLOCK
# ========================================

def save_proposal_block(
    proposal_id,
    task_id,
    block_kind,
    capacity_kind,
    start,
    end
):

    execute(
        """
        INSERT INTO proposal_blocks (
            proposal_id,
            task_id,
            block_kind,
            original_capacity_kind,
            start_at_utc,
            end_at_utc
        )
        VALUES (
            :proposal_id,
            :task_id,
            :block_kind,
            :capacity_kind,
            :start,
            :end
        )
        """,
        {
            "proposal_id": proposal_id,
            "task_id": task_id,
            "block_kind": block_kind,
            "capacity_kind": capacity_kind,
            "start": start,
            "end": end
        }
    )


# ========================================
# GENERATE AND SAVE INITIAL PROPOSAL
# ========================================

def generate_and_save_proposal(
    user_id,
    period_id
):

    try:

        # Protect concurrent changes.

        lock_student(user_id)

        period = lock_schedule_period(
            user_id,
            period_id
        )

        # Initial proposals only.
        # Recovery will be implemented separately.

        approved_version = execute(
            """
            SELECT version_id
            FROM approved_schedule_versions
            WHERE period_id = :period_id
              AND superseded_at_utc IS NULL
            FOR UPDATE
            """,
            {"period_id": period_id}
        ).first()

        if approved_version is not None:

            raise ValueError(
                "An approved schedule already exists. "
                "Use schedule recovery instead."
            )

        now = utc_now()

        # Generate the intelligent schedule.

        result = generate_schedule_proposal(

            user_id=user_id,

            period_id=period_id,

            now=now

        )

        if result["input_revision"] != period[
            "input_revision"
        ]:

            raise ValueError(
                "Academic planning data has changed."
            )

        # Rebuild capacity using the same timestamp.

        preference = UserPreference.query.filter_by(
            user_id=user_id
        ).one()

        occurrences = get_availability_occurrences(
            user_id,
            period_id
        )

        provider = build_focus_capacity_provider(

            occurrences=occurrences,

            allocation_percent=period[
                "allocation_percent"
            ],

            study_style=preference.study_style,

            temporary_trial=bool(
                preference.temporary_25_5_trial
            ),

            now=now

        )

        # Invalidate earlier unapproved initial proposals.

        execute(
            """
            UPDATE schedule_proposals
            SET proposal_status = 'STALE',
                decided_at_utc = :now
            WHERE period_id = :period_id
              AND proposal_reason = 'INITIAL'
              AND proposal_status IN ('DRAFT', 'READY')
            """,
            {
                "period_id": period_id,
                "now": now
            }
        )

        # Build proposal summary.

        summary = {

            "selected_strategy":
                result["selected_strategy"],

            "repair_improved":
                result["repair_improved"],

            "repair_attempts":
                result["repair_attempts"],

            "capacity":
                result["capacity"],

            "risk_counts":
                result["risk_counts"],

            "pending_task_count":
                result["pending_task_count"],

            "scheduled_focus_minutes":
                result["scheduled_focus_minutes"],

            "scheduled_break_minutes":
                result["scheduled_break_minutes"],

            "unscheduled_focus_minutes":
                result["unscheduled_focus_minutes"],

            "provisional_study_style":
                result["provisional_study_style"]

        }

        # Capture original capacity without
        # consuming or reserving approved capacity.

        from app.services.capacity_accounting_service import (
            capture_capacity_snapshot
        )

        summary["original_capacity_snapshot"] = (
            capture_capacity_snapshot(provider)
        )

        # Save proposal header.

        inserted = execute(
            """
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
                'INITIAL',
                'DRAFT',
                :summary,
                :created
            )
            """,
            {
                "period_id": period_id,

                "revision": result[
                    "input_revision"
                ],

                "summary": json.dumps(summary),

                "created": now
            }
        )

        proposal_id = inserted.lastrowid

        # Save study sessions and breaks.

        for session in result["sessions"]:

            save_proposal_block(

                proposal_id=proposal_id,

                task_id=session["task_id"],

                block_kind=session["kind"],

                capacity_kind="NORMAL",

                start=session["start_at_utc"],

                end=session["end_at_utc"]

            )

        # Save protected reserve windows.

        for window in provider.reserve_windows:

            save_proposal_block(

                proposal_id=proposal_id,

                task_id=None,

                block_kind="RESERVE",

                capacity_kind="RESERVE",

                start=window.start,

                end=window.end

            )

        # Save unplaced workload and risk evaluations.

        for risk in result["deadline_risks"]:

            remaining = result["remaining_minutes"][
                risk.task_id
            ]

            explanation = (
                risk.reason
                + " "
                + risk.recommended_action
            )[:800]

            if remaining > 0:

                execute(
                    """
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
                    """,
                    {
                        "proposal_id": proposal_id,

                        "task_id": risk.task_id,

                        "minutes": remaining,

                        "reason": map_unplaced_reason(
                            risk
                        ),

                        "explanation": explanation
                    }
                )

            risk_state = risk.warning_level

            if risk_state == "UNRESOLVED":

                risk_state = "UNRESOLVED_SEARCH"

            execute(
                """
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
                    :evaluated_at,
                    :remaining,
                    :usable,
                    :risk_state,
                    :reason,
                    :explanation
                )
                """,
                {
                    "period_id": period_id,

                    "task_id": risk.task_id,

                    "evaluated_at": now,

                    "remaining": risk.required_minutes,

                    "usable": provider(
                        risk.deadline
                    ),

                    "risk_state": risk_state,

                    "reason": map_risk_reason(risk),

                    "explanation": explanation
                }
            )

        # Proposal is ready for student review.

        execute(
            """
            UPDATE schedule_proposals
            SET proposal_status = 'READY'
            WHERE proposal_id = :proposal_id
            """,
            {"proposal_id": proposal_id}
        )

        db.session.commit()

        return proposal_id

    except Exception:

        db.session.rollback()

        raise


# ========================================
# GET OWNED PROPOSAL
# ========================================

def get_saved_proposal(user_id, proposal_id):

    proposal = execute(
        """
        SELECT
            sp.*,
            pp.input_revision AS current_input_revision,
            pp.period_status
        FROM schedule_proposals sp
        JOIN planning_periods pp
            ON pp.period_id = sp.period_id
        WHERE sp.proposal_id = :proposal_id
          AND pp.user_id = :user_id
        """,
        {
            "proposal_id": proposal_id,
            "user_id": user_id
        }
    ).mappings().first()

    if proposal is None:

        return None

    result = dict(proposal)

    result["summary"] = json.loads(
        proposal["summary"] or "{}"
    )

    result["is_stale"] = (

        proposal["proposal_status"] == "STALE"

        or proposal["source_input_revision"]
        != proposal["current_input_revision"]

    )

    result["blocks"] = [

        dict(row)

        for row in execute(
            """
            SELECT
                pb.*,
                mt.title AS main_task_title,
                et.subtask_title
            FROM proposal_blocks pb
            LEFT JOIN executable_tasks et
                ON et.task_id = pb.task_id
            LEFT JOIN main_tasks mt
                ON mt.main_task_id = et.main_task_id
            WHERE pb.proposal_id = :proposal_id
            ORDER BY pb.start_at_utc,
                     pb.proposal_block_id
            """,
            {"proposal_id": proposal_id}
        ).mappings()

    ]

    result["unplaced_tasks"] = [

        dict(row)

        for row in execute(
            """
            SELECT
                put.*,
                mt.title AS main_task_title,
                et.subtask_title
            FROM proposal_unplaced_tasks put
            JOIN executable_tasks et
                ON et.task_id = put.task_id
            JOIN main_tasks mt
                ON mt.main_task_id = et.main_task_id
            WHERE put.proposal_id = :proposal_id
            ORDER BY put.task_id
            """,
            {"proposal_id": proposal_id}
        ).mappings()

    ]

    return result
