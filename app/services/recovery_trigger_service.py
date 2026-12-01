
from collections import defaultdict

from app.algorithms.missed_session_detector import (
    MissedSessionDetector
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now
)


def get_recovery_triggers(
    user_id,
    period_id,
    now=None
):

    if now is None:

        now = utc_now()

    version = execute("""
        SELECT
            pp.period_id,
            pp.period_status,
            pp.input_revision,
            av.version_id,
            av.version_number,
            av.approved_at_utc,
            sp.source_input_revision
        FROM planning_periods pp
        JOIN approved_schedule_versions av
            ON av.period_id = pp.period_id
            AND av.superseded_at_utc IS NULL
        JOIN schedule_proposals sp
            ON sp.proposal_id = av.approved_proposal_id
        WHERE pp.period_id = :period_id
          AND pp.user_id = :user_id
    """, {

        "user_id": user_id,

        "period_id": period_id

    }).mappings().one_or_none()

    if version is None:

        return None

    blocks = execute("""
        SELECT
            ab.approved_block_id,
            ab.task_id,
            ab.start_at_utc,
            ab.end_at_utc,
            et.progress_state,
            et.remaining_focus_minutes,
            et.subtask_title,
            mt.title AS main_task_title,
            mt.deleted_at_utc
        FROM approved_schedule_blocks ab
        JOIN executable_tasks et
            ON et.task_id = ab.task_id
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE ab.version_id = :version_id
          AND ab.block_kind = 'STUDY'
          AND mt.user_id = :user_id
        ORDER BY ab.start_at_utc
    """, {

        "version_id": version["version_id"],

        "user_id": user_id

    }).mappings().all()

    activity = execute("""
        SELECT
            ws.approved_block_id,
            ws.session_state,
            wl.verification_state
        FROM work_sessions ws
        JOIN approved_schedule_blocks ab
            ON ab.approved_block_id = ws.approved_block_id
        LEFT JOIN work_logs wl
            ON wl.session_id = ws.session_id
        JOIN executable_tasks et
            ON et.task_id = ws.task_id
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE ab.version_id = :version_id
          AND mt.user_id = :user_id
    """, {

        "version_id": version["version_id"],

        "user_id": user_id

    }).mappings().all()

    session_states = defaultdict(list)

    verification_states = defaultdict(list)

    for record in activity:

        block_id = record["approved_block_id"]

        session_states[block_id].append(
            record["session_state"]
        )

        if record["verification_state"]:

            verification_states[block_id].append(
                record["verification_state"]
            )

    assessments = []

    missed = []

    obsolete = []

    review_required = []

    for block in blocks:

        block_id = block["approved_block_id"]

        result = MissedSessionDetector.assess(

            start=block["start_at_utc"],

            end=block["end_at_utc"],

            now=now,

            task_completed=(
                block["progress_state"] == "COMPLETED"
            ),

            task_deleted=(
                block["deleted_at_utc"] is not None
            ),

            session_states=session_states[block_id],

            verification_states=verification_states[block_id]

        )

        item = dict(block)

        item.update({

            "status": result.status,

            "reason": result.reason,

            "recovery_required": result.recovery_required

        })

        assessments.append(item)

        if result.status == "MISSED":

            missed.append(item)

        elif (
            result.status == "NO_LONGER_REQUIRED"
            and result.recovery_required
        ):

            obsolete.append(item)

        elif result.status in (
            "REVIEW_REQUIRED",
            "UNCERTAIN",
            "IN_PROGRESS"
        ):

            review_required.append(item)

    inputs_changed = (

        version["input_revision"]

        != version["source_input_revision"]

    )

    reasons = []

    if inputs_changed:

        reasons.append("ACADEMIC_INPUTS_CHANGED")

    if missed:

        reasons.append("MISSED_SESSIONS")

    # A verified early session may leave the workload unchanged (No progress).
    # Its old reservation still needs replacement, even without a revision bump.
    if any(item["status"] == "RECORDED" and item["start_at_utc"] > now
           for item in assessments):
        reasons.append("USED_FUTURE_SESSIONS")

    if obsolete:

        reasons.append("OBSOLETE_SESSIONS")

    closed = version["period_status"] == "CLOSED"

    recovery_required = bool(reasons) and not closed

    return {

        "period_id": period_id,

        "version_id": version["version_id"],

        "version_number": version["version_number"],

        "inputs_changed": inputs_changed,

        "needs_recovery": recovery_required,

        "can_generate_recovery": (
            recovery_required and not review_required
        ),

        "recovery_reasons": reasons,

        "missed_session_count": len(missed),

        "obsolete_session_count": len(obsolete),

        "review_required_count": len(review_required),

        "missed_sessions": missed,

        "obsolete_sessions": obsolete,

        "review_required_sessions": review_required,

        "assessments": assessments

    }
