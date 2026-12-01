# CALENDAR_LOCK_INTERFACE

from flask import (
    abort as lock_abort,
    flash as lock_flash,
    g as lock_g,
    redirect as lock_redirect,
    request as lock_request
)

from app.services.schedule_lock_service import (
    get_owned_block,
    get_locked_blocks,
    change_block_lock
)

from app.services.schedule_persistence_service import (
    execute as lock_execute,
    utc_now as lock_now
)

# CALENDAR_TIMER_INTEGRATION
from uuid import uuid4

from app.services.dependency_service import (
    get_dependency_status
)


from datetime import timezone
from zoneinfo import ZoneInfo

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    url_for
)

from app.routes.planning import (
    planning_access_required
)

from app.services.planning_period_service import (
    get_planning_period
)

from app.services.availability_occurrence_service import (
    get_student_timezone
)

from app.services.schedule_persistence_service import (
    execute,
    generate_and_save_proposal,
    get_saved_proposal
)

from app.services.schedule_approval_service import (
    approve_schedule_proposal,
    reject_schedule_proposal,
    get_approved_schedule,
    get_schedule_version_history
)


schedules_bp = Blueprint(
    "schedules",
    __name__,
    url_prefix="/schedules"
)


def owned_period_or_404(period_id):

    period = get_planning_period(
        g.current_user.user_id,
        period_id
    )

    if period is None:
        abort(404)

    return period


def owned_proposal_or_404(proposal_id):

    proposal = get_saved_proposal(
        g.current_user.user_id,
        proposal_id
    )

    if proposal is None:
        abort(404)

    return proposal


def prepare_calendar_blocks(blocks, user_id):

    student_timezone = get_student_timezone(
        user_id
    )

    if isinstance(student_timezone, str):

        student_timezone = ZoneInfo(
            student_timezone
        )

    prepared = []

    for block in blocks:

        item = dict(block)

        start = block["start_at_utc"]

        end = block["end_at_utc"]

        if start.tzinfo is None:

            start = start.replace(
                tzinfo=timezone.utc
            )

        if end.tzinfo is None:

            end = end.replace(
                tzinfo=timezone.utc
            )

        local_start = start.astimezone(
            student_timezone
        )

        local_end = end.astimezone(
            student_timezone
        )

        kind = block["block_kind"]

        if kind == "STUDY":

            title = (
                block.get("main_task_title")
                or "Academic task"
            )

            if block.get("subtask_title"):

                title += (
                    " / " + block["subtask_title"]
                )

        elif kind == "BREAK":

            title = "Suggested break"

        else:

            title = "Protected reserve"

        item.update({

            "title": title,

            "local_date": local_start.strftime(
                "%Y-%m-%d"
            ),

            "date_label": local_start.strftime(
                "%A, %d %B %Y"
            ),

            "start_label": local_start.strftime(
                "%I:%M %p"
            ),

            "end_label": local_end.strftime(
                "%I:%M %p"
            ),

            "duration_minutes": int(
                (end - start).total_seconds() // 60
            )

        })

        prepared.append(item)

    return prepared


@schedules_bp.get("/")
@planning_access_required
def workspace_entry():
    from app.routes.planning import open_period_tool
    return open_period_tool("calendar")


@schedules_bp.get("/<int:period_id>/")
@planning_access_required
def index(period_id):

    period = owned_period_or_404(period_id)

    user_id = g.current_user.user_id

    schedule = get_approved_schedule(
        user_id,
        period_id
    )

    proposals = execute(
        """
        SELECT
            proposal_id,
            proposal_status,
            proposal_reason,
            source_input_revision,
            created_at_utc
        FROM schedule_proposals
        WHERE period_id = :period_id
        ORDER BY proposal_id DESC
        """,
        {"period_id": period_id}
    ).mappings().all()

    blocks = []

    if schedule is not None:

        blocks = prepare_calendar_blocks(
            schedule["blocks"],
            user_id
        )

    ready_tasks = set()

    if schedule is not None and period.period_status != "CLOSED":

        ready_tasks = set(
            get_dependency_status(user_id)["ready_task_ids"]
        )

    locked_ids = {
        item["approved_block_id"]
        for item in get_locked_blocks(
            user_id,
            period_id
        )
    }

    lock_time = lock_now()

    for block in blocks:

        block_id = block.get("approved_block_id")

        block["is_locked"] = block_id in locked_ids

        block["can_change_lock"] = False

        if (
            block_id
            and block["block_kind"] == "STUDY"
            and period.period_status != "CLOSED"
        ):

            eligible = lock_execute(
                '''
                SELECT COUNT(*)
                FROM approved_schedule_blocks ab
                JOIN executable_tasks et
                    ON et.task_id = ab.task_id
                JOIN main_tasks mt
                    ON mt.main_task_id = et.main_task_id
                WHERE ab.approved_block_id = :block_id
                  AND mt.user_id = :user_id
                  AND ab.start_at_utc > :now
                  AND NOT EXISTS (
                      SELECT 1
                      FROM work_sessions ws
                      WHERE ws.approved_block_id =
                            ab.approved_block_id
                  )
                  AND (
                      :is_locked = 1
                      OR (
                          et.progress_state <> 'COMPLETED'
                          AND et.remaining_focus_minutes > 0
                          AND mt.deleted_at_utc IS NULL
                      )
                  )
                ''',
                {
                    "block_id": block_id,
                    "user_id": user_id,
                    "now": lock_time,
                    "is_locked": int(block["is_locked"])
                }
            ).scalar()

            block["can_change_lock"] = bool(eligible)

        block["can_start"] = (
            block["block_kind"] == "STUDY"
            and block["task_id"] in ready_tasks
            and period.period_status != "CLOSED"
        )

        block["event_uuid"] = str(uuid4())

    history = get_schedule_version_history(
        user_id,
        period_id
    )

    return render_template(
        "schedules/index.html",
        period=period,
        schedule=schedule,
        proposals=proposals,
        blocks=blocks,
        history=history
    )


@schedules_bp.post("/<int:period_id>/generate")
@planning_access_required
def generate(period_id):

    owned_period_or_404(period_id)

    try:

        proposal_id = generate_and_save_proposal(
            g.current_user.user_id,
            period_id
        )

        flash(
            "Intelligent schedule generated successfully.",
            "success"
        )

        return redirect(
            url_for(
                "schedules.preview",
                proposal_id=proposal_id
            )
        )

    except ValueError as error:

        flash(str(error), "error")

        return redirect(
            url_for(
                "schedules.index",
                period_id=period_id
            )
        )


@schedules_bp.get("/proposal/<int:proposal_id>")
@planning_access_required
def preview(proposal_id):

    proposal = owned_proposal_or_404(
        proposal_id
    )

    if proposal['proposal_reason'] == 'WHAT_IF':
        return redirect(url_for('what_if.preview', proposal_id=proposal_id))

    if (
        (
            proposal["proposal_reason"] == "RECOVERY"
            and proposal["summary"].get("recovery_workflow")
                == "FULL_RECOVERY"
        )
        or proposal["proposal_reason"] == "RESTORE"
    ):

        comparison = prepare_recovery_comparison(
            proposal
        )

        return render_template(
            "schedules/recovery_preview.html",
            proposal=proposal,
            comparison=comparison
        )

    blocks = prepare_calendar_blocks(
        proposal["blocks"],
        g.current_user.user_id
    )

    return render_template(
        "schedules/preview.html",
        proposal=proposal,
        blocks=blocks
    )


@schedules_bp.post(
    "/proposal/<int:proposal_id>/approve"
)
@planning_access_required
def approve(proposal_id):

    proposal = owned_proposal_or_404(
        proposal_id
    )

    if proposal['proposal_reason'] == 'WHAT_IF' or proposal.get('scenario_id') is not None:
        abort(403)

    period_id = proposal["period_id"]

    try:

        from app.extensions import db

        user_id = g.current_user.user_id

        is_recovery = (
            proposal["proposal_reason"] in (
                "RECOVERY", "RESTORE"
            )
        )

        # End the earlier read transaction before
        # starting the locked approval transaction.
        db.session.rollback()

        if is_recovery:

            from app.services.recovery_approval_service import (
                approve_recovery_proposal
            )

            approve_recovery_proposal(
                user_id,
                proposal_id
            )

        else:

            approve_schedule_proposal(
                user_id,
                proposal_id
            )

        flash(
            "Your academic schedule has been approved.",
            "success"
        )

        return redirect(
            url_for(
                "schedules.index",
                period_id=period_id
            )
        )

    except ValueError as error:

        flash(str(error), "error")

        return redirect(
            url_for(
                "schedules.preview",
                proposal_id=proposal_id
            )
        )


@schedules_bp.post(
    "/proposal/<int:proposal_id>/reject"
)
@planning_access_required
def reject(proposal_id):

    proposal = owned_proposal_or_404(
        proposal_id
    )

    if proposal['proposal_reason'] == 'WHAT_IF' or proposal.get('scenario_id') is not None:
        abort(403)

    period_id = proposal["period_id"]

    try:

        reject_schedule_proposal(
            g.current_user.user_id,
            proposal_id
        )

        flash(
            "Schedule proposal rejected.",
            "success"
        )

    except ValueError as error:

        flash(str(error), "error")

    return redirect(
        url_for(
            "schedules.index",
            period_id=period_id
        )
    )


@schedules_bp.post("/blocks/<int:block_id>/lock")
@planning_access_required
def change_calendar_lock(block_id):

    user_id = lock_g.current_user.user_id

    try:

        block = get_owned_block(
            user_id,
            block_id
        )

    except ValueError:

        lock_abort(404)

    try:

        result = change_block_lock(

            user_id=user_id,

            approved_block_id=block_id,

            event_kind=lock_request.form.get(
                "event_kind"
            ),

            note=lock_request.form.get(
                "note"
            )

        )

        if result["is_locked"]:

            lock_flash(
                "Study session locked successfully.",
                "success"
            )

        else:

            lock_flash(
                "Study session unlocked successfully.",
                "success"
            )

    except ValueError as error:

        lock_flash(str(error), "error")

    return lock_redirect(
        "/schedules/" + str(block["period_id"]) + "/"
    )


# ========================================
# GENERATE INTELLIGENT RECOVERY
# ========================================

@schedules_bp.post("/<int:period_id>/recover")
@planning_access_required
def generate_recovery(period_id):

    owned_period_or_404(period_id)

    from app.services.recovery_persistence_service import (
        generate_and_save_recovery_proposal
    )

    try:

        proposal_id = generate_and_save_recovery_proposal(
            g.current_user.user_id,
            period_id
        )

        flash(
            "Recovery proposal generated successfully.",
            "success"
        )

        return redirect(url_for(
            "schedules.preview",
            proposal_id=proposal_id
        ))

    except ValueError as error:

        flash(str(error), "error")

        return redirect(url_for(
            "schedules.index",
            period_id=period_id
        ))


# ========================================
# PREPARE RECOVERY COMPARISON
# ========================================

def prepare_recovery_comparison(proposal):

    summary = proposal["summary"]

    base_version_id = summary.get(
        "replaces_version_id"
    )

    records = execute("""
        SELECT
            ab.*,
            mt.title AS main_task_title,
            et.subtask_title
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        JOIN planning_periods pp
            ON pp.period_id = av.period_id
        LEFT JOIN executable_tasks et
            ON et.task_id = ab.task_id
        LEFT JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE av.version_id = :version_id
          AND av.period_id = :period_id
          AND pp.user_id = :user_id
          AND ab.start_at_utc > :created_at
        ORDER BY ab.start_at_utc
    """, {

        "version_id": base_version_id,
        "period_id": proposal["period_id"],
        "user_id": g.current_user.user_id,
        "created_at": proposal["created_at_utc"]

    }).mappings().all()

    old_blocks = prepare_calendar_blocks(
        records,
        g.current_user.user_id
    )

    new_blocks = prepare_calendar_blocks(
        proposal["blocks"],
        g.current_user.user_id
    )

    old_by_id = {
        block["approved_block_id"]: block
        for block in old_blocks
    }

    new_by_id = {
        block["proposal_block_id"]: block
        for block in new_blocks
    }

    changes = execute("""
        SELECT *
        FROM proposal_change_items
        WHERE proposal_id = :proposal_id
        ORDER BY change_id
    """, {

        "proposal_id": proposal["proposal_id"]

    }).mappings().all()

    comparison = []

    for change in changes:

        comparison.append({

            "kind": change["change_kind"],

            "reason": change["reason"],

            "old": old_by_id.get(
                change["old_block_id"]
            ),

            "new": new_by_id.get(
                change["new_proposal_block_id"]
            )

        })

    current = get_approved_schedule(
        g.current_user.user_id,
        proposal["period_id"]
    )

    base_changed = (
        current is None
        or current["version_id"] != base_version_id
    )

    titles = execute("""
        SELECT
            et.task_id,
            mt.title AS main_task_title,
            et.subtask_title
        FROM executable_tasks et
        JOIN main_tasks mt
            ON mt.main_task_id = et.main_task_id
        WHERE mt.user_id = :user_id
    """, {

        "user_id": g.current_user.user_id

    }).mappings().all()

    task_titles = {}

    for task in titles:

        title = task["main_task_title"]

        if task["subtask_title"]:
            title += " / " + task["subtask_title"]

        task_titles[task["task_id"]] = title

    risks = []

    for risk in summary.get("deadline_risks", []):

        risks.append({

            **risk,

            "title": task_titles.get(
                risk["task_id"],
                "Academic task"
            )

        })

    return {

        "old_blocks": old_blocks,
        "new_blocks": new_blocks,
        "changes": comparison,
        "risks": risks,
        "base_changed": base_changed

    }


# ========================================
# RESTORE PREVIOUS APPROVED VERSION
# ========================================

@schedules_bp.post(
    "/<int:period_id>/restore/<int:version_id>"
)
@planning_access_required
def restore_version(period_id, version_id):

    owned_period_or_404(period_id)

    from app.extensions import db

    from app.services.schedule_restore_service import (
        generate_restore_proposal
    )

    user_id = g.current_user.user_id

    db.session.rollback()

    try:

        proposal_id = generate_restore_proposal(
            user_id,
            period_id,
            version_id
        )

        flash(
            "Restoration proposal generated successfully.",
            "success"
        )

        return redirect(url_for(
            "schedules.preview",
            proposal_id=proposal_id
        ))

    except ValueError as error:

        flash(str(error), "error")

        return redirect(url_for(
            "schedules.index",
            period_id=period_id
        ))
