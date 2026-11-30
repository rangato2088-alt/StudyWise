
from datetime import timedelta

import pytest

from test_study_progress_browser import (
    app,
    students,
    browser_student
)

from app.extensions import db

from app.services.schedule_persistence_service import (
    execute
)

from app.services.recovery_orchestration_service import (
    generate_recovery_preview
)

from app.services.recovery_snapshot_service import (
    get_recovery_snapshot
)

from app.services.schedule_lock_service import (
    lock_schedule_block
)


def mark_changed(student):

    execute("""
        UPDATE planning_periods
        SET input_revision = input_revision + 1
        WHERE period_id = :period_id
    """, {

        "period_id": student["period_id"]

    })

    db.session.commit()


def preview(student, now=None):

    return generate_recovery_preview(

        student["user_id"],

        student["period_id"],

        now=now

    )


def get_blocks(student):

    return execute("""
        SELECT ab.*
        FROM approved_schedule_blocks ab
        JOIN approved_schedule_versions av
            ON av.version_id = ab.version_id
        WHERE av.period_id = :period_id
        ORDER BY ab.approved_block_id
    """, {

        "period_id": student["period_id"]

    }).mappings().all()


def count_proposals(student):

    return execute("""
        SELECT COUNT(*)
        FROM schedule_proposals
        WHERE period_id = :period_id
    """, {

        "period_id": student["period_id"]

    }).scalar()


def count_ledger_events(student):

    return execute("""
        SELECT COUNT(*)
        FROM capacity_ledger_events le
        JOIN capacity_segments cs
            ON cs.capacity_segment_id =
               le.capacity_segment_id
        WHERE cs.period_id = :period_id
    """, {

        "period_id": student["period_id"]

    }).scalar()


# ========================================
# RECOVERY GENERATION
# ========================================

def test_recovery_not_required(browser_student):

    with pytest.raises(

        ValueError,

        match="not required"

    ):

        preview(browser_student)


def test_changed_inputs_generate_preview(
    browser_student
):

    mark_changed(browser_student)

    result = preview(browser_student)

    assert result["proposal_status"] == "PREVIEW"

    assert result["proposal_reason"] == "RECOVERY"

    assert result["base_version_id"] > 0


def test_existing_valid_workload_preserved(
    browser_student
):

    mark_changed(browser_student)

    result = preview(browser_student)

    assert result["scheduled_focus_minutes"] == 60

    assert result["unscheduled_focus_minutes"] == 0


def test_workload_conservation(browser_student):

    mark_changed(browser_student)

    result = preview(browser_student)

    assert (

        result["scheduled_focus_minutes"]

        + result["unscheduled_focus_minutes"]

    ) == 60


def test_no_unnecessary_rearrangement(
    browser_student
):

    mark_changed(browser_student)

    result = preview(browser_student)

    assert not result["repair_improved"]

    assert result["change_counts"]["MOVE"] == 0

    assert result["change_counts"]["REMOVE"] == 0


def test_reserve_not_used_unnecessarily(
    browser_student
):

    mark_changed(browser_student)

    result = preview(browser_student)

    assert result["additional_reserve_minutes"] == 0


# ========================================
# UPDATED ACADEMIC WORKLOAD
# ========================================

def test_increased_workload_recovered(
    browser_student
):

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 90
        WHERE task_id = :task_id
    """, {

        "task_id": browser_student["task_id"]

    })

    mark_changed(browser_student)

    result = preview(browser_student)

    assert result["scheduled_focus_minutes"] == 90

    assert result["unscheduled_focus_minutes"] == 0


def test_reduced_workload_reconciled(
    browser_student
):

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 15
        WHERE task_id = :task_id
    """, {

        "task_id": browser_student["task_id"]

    })

    mark_changed(browser_student)

    result = preview(browser_student)

    assert result["scheduled_focus_minutes"] == 15

    assert result["unscheduled_focus_minutes"] == 0


def test_completed_task_no_longer_scheduled(
    browser_student
):

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 0,
            progress_state = 'COMPLETED',
            completed_at_utc = UTC_TIMESTAMP(3)
        WHERE task_id = :task_id
    """, {

        "task_id": browser_student["task_id"]

    })

    mark_changed(browser_student)

    result = preview(browser_student)

    assert result["scheduled_focus_minutes"] == 0

    assert result["unscheduled_focus_minutes"] == 0


# ========================================
# STUDENT LOCK PROTECTION
# ========================================

def test_locked_session_preserved(browser_student):

    snapshot = get_recovery_snapshot(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    selected = next(

        item

        for item in snapshot["future"]

        if item["block"].kind == "STUDY"

    )

    lock_schedule_block(

        browser_student["user_id"],

        selected["approved_block_id"]

    )

    mark_changed(browser_student)

    result = preview(browser_student)

    assert selected["block"] in (
        result["schedule"].blocks
    )


def test_invalid_locked_session_blocks_recovery(
    browser_student
):

    snapshot = get_recovery_snapshot(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    selected = next(

        item

        for item in snapshot["future"]

        if item["block"].kind == "STUDY"

    )

    lock_schedule_block(

        browser_student["user_id"],

        selected["approved_block_id"]

    )

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 10
        WHERE task_id = :task_id
    """, {

        "task_id": browser_student["task_id"]

    })

    mark_changed(browser_student)

    with pytest.raises(ValueError):

        preview(browser_student)


# ========================================
# HISTORICAL AND SECURITY PROTECTION
# ========================================

def test_historical_sessions_not_reallocated(
    browser_student
):

    snapshot = get_recovery_snapshot(

        browser_student["user_id"],

        browser_student["period_id"]

    )

    first = next(

        item["block"]

        for item in snapshot["future"]

        if item["block"].kind == "STUDY"

    )

    result = preview(

        browser_student,

        now=max(
            item["block"].end
            for item in snapshot["future"]
        ) + timedelta(minutes=1)

    )

    assert result["historical_blocks"]

    assert first not in result["schedule"].blocks

    assert all(

        block.start >= result["generated_at_utc"]

        for block in result["schedule"].blocks

    )


def test_foreign_student_rejected(
    browser_student,
    students
):

    with pytest.raises(ValueError):

        generate_recovery_preview(

            students[1],

            browser_student["period_id"]

        )


# ========================================
# READ-ONLY PREVIEW GUARANTEES
# ========================================

def test_preview_does_not_modify_calendar(
    browser_student
):

    mark_changed(browser_student)

    before = get_blocks(browser_student)

    preview(browser_student)

    after = get_blocks(browser_student)

    assert before == after


def test_preview_does_not_create_proposal(
    browser_student
):

    mark_changed(browser_student)

    before = count_proposals(browser_student)

    preview(browser_student)

    assert count_proposals(browser_student) == before


def test_preview_does_not_consume_ledger_capacity(
    browser_student
):

    mark_changed(browser_student)

    before = count_ledger_events(browser_student)

    preview(browser_student)

    assert count_ledger_events(browser_student) == before


def test_preview_does_not_change_task_workload(
    browser_student
):

    mark_changed(browser_student)

    query = """
        SELECT remaining_focus_minutes
        FROM executable_tasks
        WHERE task_id = :task_id
    """

    params = {

        "task_id": browser_student["task_id"]

    }

    before = execute(
        query, params
    ).scalar_one()

    preview(browser_student)

    after = execute(
        query, params
    ).scalar_one()

    assert before == after
