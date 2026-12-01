import pytest
from test_recovery_approval_service import (
    app, students, browser_student, generate, approve, proposal, active_version, get_events)
from test_recovery_orchestration_service import mark_changed
from app.extensions import db
from app.services.schedule_restore_service import generate_restore_proposal
from app.services.schedule_approval_service import get_schedule_version_history, reject_schedule_proposal
from app.services.schedule_persistence_service import execute
from app.services import recovery_approval_service as recovery

@pytest.fixture
def previous(browser_student):
    source = active_version(browser_student)
    approve(browser_student, generate(browser_student))
    return source

def restore(student, source):
    return generate_restore_proposal(student["user_id"], student["period_id"], source)

def test_restore_without_recovery_trigger(browser_student, previous):
    pid = restore(browser_student, previous)
    row = proposal(browser_student, pid)
    assert row["proposal_reason"] == "RESTORE"
    assert row["proposal_status"] == "READY"
    assert row["summary"]["restore_version_id"] == previous
    assert row["summary"]["restore_matched_blocks"] > 0

def test_restore_preview_is_read_only(browser_student, previous):
    version = active_version(browser_student)
    events = get_events(browser_student)
    restore(browser_student, previous)
    assert active_version(browser_student) == version
    assert get_events(browser_student) == events

def test_restore_approval_creates_version(browser_student, previous):
    pid = restore(browser_student, previous)
    version = approve(browser_student, pid)
    history = get_schedule_version_history(browser_student["user_id"], browser_student["period_id"])
    assert len(history) == 3
    assert history[0]["version_id"] == version
    assert history[0]["version_number"] == 3
    assert history[-1]["version_id"] == previous
    assert proposal(browser_student, pid)["proposal_status"] == "APPROVED"

def test_current_version_not_restore_source(browser_student):
    with pytest.raises(ValueError, match="Previous approved version"):
        restore(browser_student, active_version(browser_student))

def test_foreign_owner_rejected(browser_student, previous, students):
    with pytest.raises(ValueError):
        generate_restore_proposal(students[1], browser_student["period_id"], previous)

def test_restore_rejected_when_stale(browser_student, previous):
    pid = restore(browser_student, previous)
    mark_changed(browser_student)
    with pytest.raises(ValueError):
        approve(browser_student, pid)

def test_restore_can_be_rejected(browser_student, previous):
    pid = restore(browser_student, previous)
    reject_schedule_proposal(browser_student["user_id"], pid)
    with pytest.raises(ValueError):
        approve(browser_student, pid)

def test_restore_preserves_completed_task(browser_student, previous):
    execute("""UPDATE executable_tasks SET remaining_focus_minutes=0,
        progress_state='COMPLETED', completed_at_utc=UTC_TIMESTAMP(3)
        WHERE task_id=:task_id""", {"task_id": browser_student["task_id"]})
    db.session.commit()
    mark_changed(browser_student)
    pid = restore(browser_student, previous)
    assert proposal(browser_student, pid)["summary"]["scheduled_focus_minutes"] == 0
    approve(browser_student, pid)
    assert execute("SELECT remaining_focus_minutes FROM executable_tasks WHERE task_id=:task_id",
                   {"task_id": browser_student["task_id"]}).scalar_one() == 0

def test_restore_rollback(browser_student, previous, monkeypatch):
    pid = restore(browser_student, previous)
    version = active_version(browser_student)
    events = get_events(browser_student)
    original = recovery.record_approved_capacity_reservations
    def fail(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("Restore rollback test")
    monkeypatch.setattr(recovery, "record_approved_capacity_reservations", fail)
    with pytest.raises(RuntimeError, match="Restore rollback test"):
        approve(browser_student, pid)
    assert active_version(browser_student) == version
    assert get_events(browser_student) == events
    assert proposal(browser_student, pid)["proposal_status"] == "READY"

def test_restore_preserves_ledger_balance(browser_student, previous):
    approve(browser_student, restore(browser_student, previous))
    signs = {"RESERVED": 1, "RELEASED": -1, "CONSUMED": -1, "EXPIRED": -1}
    assert sum(signs[e["event_kind"]]*e["affected_minutes"] for e in get_events(browser_student)) == 70
