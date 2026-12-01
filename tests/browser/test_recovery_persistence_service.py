
import pytest

from test_recovery_orchestration_service import (
    app,
    students,
    browser_student,
    mark_changed,
    get_blocks,
    count_proposals,
    count_ledger_events
)

from app.extensions import db

from app.services import recovery_persistence_service as recovery

from app.services.schedule_persistence_service import (
    execute,
    get_saved_proposal
)


def save(student):

    return recovery.generate_and_save_recovery_proposal(

        student["user_id"],

        student["period_id"]

    )


def proposal(student, proposal_id):

    return get_saved_proposal(

        student["user_id"],

        proposal_id

    )


def generate(student):

    mark_changed(student)

    return save(student)


def get_changes(proposal_id):

    return execute("""
        SELECT *
        FROM proposal_change_items
        WHERE proposal_id = :proposal_id
        ORDER BY change_id
    """, {

        "proposal_id": proposal_id

    }).mappings().all()


def active_version(student):

    return execute("""
        SELECT version_id
        FROM approved_schedule_versions
        WHERE period_id = :period_id
          AND superseded_at_utc IS NULL
    """, {

        "period_id": student["period_id"]

    }).scalar_one()


# ========================================
# PROPOSAL PERSISTENCE
# ========================================

def test_recovery_proposal_saved(browser_student):

    proposal_id = generate(browser_student)

    assert proposal_id > 0


def test_proposal_ready_for_approval(browser_student):

    result = proposal(

        browser_student,

        generate(browser_student)

    )

    assert result["proposal_status"] == "READY"

    assert result["proposal_reason"] == "RECOVERY"

    assert not result["is_stale"]


def test_base_version_recorded(browser_student):

    version_id = active_version(browser_student)

    result = proposal(

        browser_student,

        generate(browser_student)

    )

    assert result["summary"]["replaces_version_id"] == (
        version_id
    )


def test_full_recovery_identified(browser_student):

    result = proposal(

        browser_student,

        generate(browser_student)

    )

    assert result["summary"]["recovery_workflow"] == (
        "FULL_RECOVERY"
    )


def test_future_study_blocks_saved(browser_student):

    result = proposal(

        browser_student,

        generate(browser_student)

    )

    assert any(

        block["block_kind"] == "STUDY"

        for block in result["blocks"]

    )


def test_workload_summary_saved(browser_student):

    result = proposal(

        browser_student,

        generate(browser_student)

    )

    assert result["summary"][
        "scheduled_focus_minutes"
    ] == 60

    assert result["summary"][
        "unscheduled_focus_minutes"
    ] == 0


def test_original_capacity_provenance_saved(
    browser_student
):

    result = proposal(

        browser_student,

        generate(browser_student)

    )

    assert all(

        block["original_capacity_kind"] == "NORMAL"

        for block in result["blocks"]

    )


# ========================================
# CHANGE TRACKING
# ========================================

def test_calendar_changes_persisted(browser_student):

    proposal_id = generate(browser_student)

    changes = get_changes(proposal_id)

    assert changes

    assert all(

        change["change_kind"] == "KEEP"

        for change in changes

    )


def test_keep_changes_reference_both_blocks(
    browser_student
):

    changes = get_changes(

        generate(browser_student)

    )

    assert all(

        change["old_block_id"] is not None

        and change["new_proposal_block_id"] is not None

        for change in changes

    )


def test_added_workload_creates_changes(
    browser_student
):

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 90
        WHERE task_id = :task_id
    """, {

        "task_id": browser_student["task_id"]

    })

    changes = get_changes(

        generate(browser_student)

    )

    assert any(

        change["change_kind"] == "ADD"

        for change in changes

    )


def test_completed_task_removal_proposal(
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

    proposal_id = generate(browser_student)

    result = proposal(
        browser_student,
        proposal_id
    )

    assert result["proposal_status"] == "READY"

    assert result["summary"][
        "scheduled_focus_minutes"
    ] == 0

    assert any(

        change["change_kind"] == "REMOVE"

        for change in get_changes(proposal_id)

    )


def test_unallocated_workload_saved(browser_student):

    execute("""
        UPDATE executable_tasks
        SET remaining_focus_minutes = 300
        WHERE task_id = :task_id
    """, {

        "task_id": browser_student["task_id"]

    })

    result = proposal(

        browser_student,

        generate(browser_student)

    )

    assert result["unplaced_tasks"]

    total = sum(

        item["unplaced_minutes"]

        for item in result["unplaced_tasks"]

    )

    assert total == result["summary"][
        "unscheduled_focus_minutes"
    ]


# ========================================
# APPROVED CALENDAR PROTECTION
# ========================================

def test_approved_calendar_unchanged(
    browser_student
):

    before = get_blocks(browser_student)

    generate(browser_student)

    assert get_blocks(browser_student) == before


def test_active_version_unchanged(browser_student):

    before = active_version(browser_student)

    generate(browser_student)

    assert active_version(browser_student) == before


def test_capacity_ledger_unchanged(browser_student):

    before = count_ledger_events(browser_student)

    generate(browser_student)

    assert count_ledger_events(
        browser_student
    ) == before


def test_previous_recovery_marked_stale(
    browser_student
):

    first = generate(browser_student)

    second = save(browser_student)

    assert first != second

    assert proposal(

        browser_student,

        first

    )["proposal_status"] == "STALE"

    assert proposal(

        browser_student,

        second

    )["proposal_status"] == "READY"


# ========================================
# OWNERSHIP AND VALIDATION
# ========================================

def test_recovery_not_required_rejected(
    browser_student
):

    with pytest.raises(ValueError):

        save(browser_student)


def test_foreign_student_rejected(
    browser_student,
    students
):

    mark_changed(browser_student)

    with pytest.raises(ValueError):

        recovery.generate_and_save_recovery_proposal(

            students[1],

            browser_student["period_id"]

        )


def test_foreign_student_cannot_read_proposal(
    browser_student,
    students
):

    proposal_id = generate(browser_student)

    assert get_saved_proposal(

        students[1],

        proposal_id

    ) is None


# ========================================
# TRANSACTION ROLLBACK
# ========================================

def test_failed_persistence_rolls_back(
    browser_student,
    monkeypatch
):

    mark_changed(browser_student)

    before = count_proposals(browser_student)

    original = recovery.save_recovery_blocks

    def fail(*args, **kwargs):

        original(*args, **kwargs)

        raise RuntimeError(
            "Simulated persistence failure."
        )

    monkeypatch.setattr(

        recovery,

        "save_recovery_blocks",

        fail

    )

    with pytest.raises(

        RuntimeError,

        match="Simulated persistence failure"

    ):

        save(browser_student)

    assert count_proposals(
        browser_student
    ) == before


def test_failure_preserves_previous_ready_proposal(
    browser_student,
    monkeypatch
):

    first = generate(browser_student)

    def fail(*args, **kwargs):

        raise RuntimeError(
            "Simulated change persistence failure."
        )

    monkeypatch.setattr(

        recovery,

        "save_recovery_changes",

        fail

    )

    with pytest.raises(RuntimeError):

        save(browser_student)

    assert proposal(

        browser_student,

        first

    )["proposal_status"] == "READY"
