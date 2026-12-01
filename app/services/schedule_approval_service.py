
from app.extensions import db

from app.services.planning_period_service import (
    lock_student
)

from app.services.schedule_persistence_service import (
    execute,
    utc_now,
    lock_schedule_period
)


# ========================================
# LOCK OWNED PROPOSAL
# ========================================

def lock_owned_proposal(user_id, proposal_id):

    lock_student(user_id)

    reference = execute(
        """
        SELECT sp.period_id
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

    if reference is None:

        raise ValueError(
            "Schedule proposal not found."
        )

    period = lock_schedule_period(
        user_id,
        reference["period_id"]
    )

    proposal = execute(
        """
        SELECT *
        FROM schedule_proposals
        WHERE proposal_id = :proposal_id
          AND period_id = :period_id
        FOR UPDATE
        """,
        {
            "proposal_id": proposal_id,
            "period_id": period["period_id"]
        }
    ).mappings().first()

    if proposal is None:

        raise ValueError(
            "Schedule proposal not found."
        )

    return period, proposal


# ========================================
# VALIDATE PROPOSAL STATUS AND REVISION
# ========================================

def validate_ready_proposal(period, proposal):

    if proposal["proposal_status"] != "READY":

        raise ValueError(
            "Only ready proposals can be approved."
        )

    if (
        proposal["source_input_revision"]
        != period["input_revision"]
    ):

        raise ValueError(
            "This proposal is outdated. "
            "Generate a new schedule first."
        )


# ========================================
# VALIDATE PROPOSAL BLOCKS
# ========================================

def validate_proposal_blocks(proposal_id, now):

    blocks = execute(
        """
        SELECT *
        FROM proposal_blocks
        WHERE proposal_id = :proposal_id
        ORDER BY start_at_utc, proposal_block_id
        FOR UPDATE
        """,
        {"proposal_id": proposal_id}
    ).mappings().all()

    if not any(
        block["block_kind"] == "STUDY"
        for block in blocks
    ):

        raise ValueError(
            "The proposal contains no study sessions."
        )

    previous_end = None

    for block in blocks:

        if block["start_at_utc"] < now:

            raise ValueError(
                "The proposal contains expired blocks. "
                "Generate a fresh schedule."
            )

        if block["end_at_utc"] <= block["start_at_utc"]:

            raise ValueError(
                "Invalid schedule block duration."
            )

        if (
            previous_end is not None
            and block["start_at_utc"] < previous_end
        ):

            raise ValueError(
                "Overlapping schedule blocks detected."
            )

        previous_end = block["end_at_utc"]

    return blocks


# ========================================
# APPROVE INITIAL SCHEDULE
# ========================================

def approve_schedule_proposal(user_id, proposal_id):

    try:

        period, proposal = lock_owned_proposal(
            user_id,
            proposal_id
        )

        validate_ready_proposal(
            period,
            proposal
        )

        if (
            proposal["proposal_reason"] != "INITIAL"
            or proposal["scenario_id"] is not None
        ):

            raise ValueError(
                "Only initial schedule proposals "
                "are supported at this stage."
            )

        period_id = period["period_id"]

        now = utc_now()

        blocks = validate_proposal_blocks(
            proposal_id,
            now
        )

        # Prevent replacing an existing approved
        # schedule without recovery validation.

        active_version = execute(
            """
            SELECT version_id
            FROM approved_schedule_versions
            WHERE period_id = :period_id
              AND superseded_at_utc IS NULL
            FOR UPDATE
            """,
            {"period_id": period_id}
        ).first()

        if active_version is not None:

            raise ValueError(
                "An approved schedule already exists. "
                "Use schedule recovery instead."
            )

        # Determine the next version number.

        latest_version = execute(
            """
            SELECT COALESCE(MAX(version_number), 0)
            FROM approved_schedule_versions
            WHERE period_id = :period_id
            """,
            {"period_id": period_id}
        ).scalar()

        version_number = latest_version + 1

        # Create the approved schedule version.

        inserted = execute(
            """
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
                :approved_at,
                NULL,
                :summary
            )
            """,
            {
                "period_id": period_id,
                "proposal_id": proposal_id,
                "version_number": version_number,
                "approved_at": now,
                "summary": "Initial schedule approved."
            }
        )

        version_id = inserted.lastrowid

        # Copy proposal blocks to the official calendar.

        execute(
            """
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
            """,
            {
                "version_id": version_id,
                "proposal_id": proposal_id
            }
        )

        # Verify that every proposed block was copied.

        copied_count = execute(
            """
            SELECT COUNT(*)
            FROM approved_schedule_blocks
            WHERE version_id = :version_id
            """,
            {"version_id": version_id}
        ).scalar()

        if copied_count != len(blocks):

            raise RuntimeError(
                "Approved schedule block count mismatch."
            )

        # Mark the accepted proposal as approved.

        execute(
            """
            UPDATE schedule_proposals
            SET proposal_status = 'APPROVED',
                decided_at_utc = :now
            WHERE proposal_id = :proposal_id
            """,
            {
                "proposal_id": proposal_id,
                "now": now
            }
        )

        # Establish original capacity and reservations
        # within the existing approval transaction.

        from app.services.capacity_accounting_service import (
            initialize_approved_capacity,
            record_approved_capacity_reservations
        )

        initialize_approved_capacity(
            user_id,
            period_id,
            proposal_id
        )

        record_approved_capacity_reservations(
            user_id,
            period_id,
            version_id
        )

        # Invalidate competing initial proposals.

        execute(
            """
            UPDATE schedule_proposals
            SET proposal_status = 'STALE',
                decided_at_utc = :now
            WHERE period_id = :period_id
              AND proposal_id <> :proposal_id
              AND proposal_reason = 'INITIAL'
              AND proposal_status IN ('DRAFT', 'READY')
            """,
            {
                "period_id": period_id,
                "proposal_id": proposal_id,
                "now": now
            }
        )

        db.session.commit()

        return version_id

    except Exception:

        db.session.rollback()

        raise


# ========================================
# REJECT PROPOSAL
# ========================================

def reject_schedule_proposal(user_id, proposal_id):

    try:

        period, proposal = lock_owned_proposal(
            user_id,
            proposal_id
        )

        if proposal["proposal_status"] != "READY":

            raise ValueError(
                "Only ready proposals can be rejected."
            )

        execute(
            """
            UPDATE schedule_proposals
            SET proposal_status = 'REJECTED',
                decided_at_utc = :now
            WHERE proposal_id = :proposal_id
            """,
            {
                "proposal_id": proposal_id,
                "now": utc_now()
            }
        )

        db.session.commit()

    except Exception:

        db.session.rollback()

        raise


# ========================================
# GET CURRENT APPROVED SCHEDULE
# ========================================

def get_approved_schedule(user_id, period_id):

    version = execute(
        """
        SELECT
            av.*,
            pp.period_status,
            pp.input_revision,
            sp.source_input_revision
        FROM approved_schedule_versions av
        JOIN planning_periods pp
            ON pp.period_id = av.period_id
        JOIN schedule_proposals sp
            ON sp.proposal_id = av.approved_proposal_id
        WHERE av.period_id = :period_id
          AND pp.user_id = :user_id
          AND av.superseded_at_utc IS NULL
        """,
        {
            "period_id": period_id,
            "user_id": user_id
        }
    ).mappings().first()

    if version is None:

        return None

    result = dict(version)

    result["needs_recovery"] = (
        version["input_revision"]
        != version["source_input_revision"]
    )

    result["blocks"] = [

        dict(row)

        for row in execute(
            """
            SELECT
                ab.*,
                mt.title AS main_task_title,
                et.subtask_title
            FROM approved_schedule_blocks ab
            LEFT JOIN executable_tasks et
                ON et.task_id = ab.task_id
            LEFT JOIN main_tasks mt
                ON mt.main_task_id = et.main_task_id
            WHERE ab.version_id = :version_id
            ORDER BY ab.start_at_utc,
                     ab.approved_block_id
            """,
            {
                "version_id": version["version_id"]
            }
        ).mappings()

    ]

    return result


# ========================================
# GET APPROVED VERSION HISTORY
# ========================================

def get_schedule_version_history(user_id, period_id):

    return [

        dict(row)

        for row in execute(
            """
            SELECT av.*
            FROM approved_schedule_versions av
            JOIN planning_periods pp
                ON pp.period_id = av.period_id
            WHERE av.period_id = :period_id
              AND pp.user_id = :user_id
            ORDER BY av.version_number DESC
            """,
            {
                "period_id": period_id,
                "user_id": user_id
            }
        ).mappings()

    ]
