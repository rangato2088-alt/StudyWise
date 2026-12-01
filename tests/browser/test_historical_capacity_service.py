from datetime import datetime, timedelta

import pytest

from test_recovery_approval_service import (
    app, students, browser_student, generate, approve,
    active_version, get_events, get_blocks, proposal
)
from app.algorithms.study_timer import TimerEvent
from app.extensions import db
from app.services import recovery_approval_service as approval
from app.services import recovery_persistence_service as persistence
from app.services import study_timer_service as timer
from app.services import study_progress_service as progress
from app.services.historical_capacity_service import (
    occupied_intervals, occupied_minutes, settle_historical_reservations
)
from app.services.recovery_snapshot_service import get_recovery_snapshot

BASE = datetime(2026, 1, 1, 8)


def at(minutes):
    return BASE + timedelta(minutes=minutes)


def events(*pairs):
    return [TimerEvent(kind, at(minute)) for kind, minute in pairs]


def test_partial_overlap():
    assert occupied_minutes([(at(-5), at(15))], at(0), at(25)) == 15


def test_late_finish_clipped():
    assert occupied_minutes([(at(10), at(40))], at(0), at(25)) == 15


def test_overlap_not_double_counted():
    assert occupied_minutes([(at(0), at(15)), (at(5), at(20))], at(0), at(25)) == 20


def test_no_overlap():
    assert occupied_minutes([(at(-20), at(-1))], at(0), at(25)) == 0


def test_pause_excluded():
    intervals = occupied_intervals(events(("START", 0), ("PAUSE", 5),
        ("RESUME", 15), ("STOP", 25)), at(30))
    assert occupied_minutes(intervals, at(0), at(25)) == 15


def test_actual_break_occupies_capacity():
    intervals = occupied_intervals(events(("START", 0), ("START_BREAK", 20),
        ("END_BREAK", 25), ("STOP", 30)), at(30))
    assert occupied_minutes(intervals, at(20), at(25)) == 5


def test_skipped_break_used_for_study():
    intervals = occupied_intervals(events(("START", 0), ("STOP", 30)), at(30))
    assert occupied_minutes(intervals, at(25), at(30)) == 5


def test_open_timer_rejected():
    with pytest.raises(ValueError):
        occupied_intervals(events(("START", 0)), at(30))


def test_round_only_after_union():
    a = BASE
    intervals = [(a, a + timedelta(seconds=40)),
                 (a + timedelta(seconds=50), a + timedelta(seconds=90))]
    assert occupied_minutes(intervals, at(0), at(2)) == 1


def elapsed_snapshot(student):
    rows = get_blocks(student)
    now = max(row["end_at_utc"] for row in rows) + timedelta(minutes=1)
    snapshot = get_recovery_snapshot(student["user_id"], student["period_id"], now=now)
    return snapshot, now


def test_unused_reservations_expire(browser_student):
    snapshot, now = elapsed_snapshot(browser_student)
    result = settle_historical_reservations(snapshot, now)
    assert result["expired_minutes"] == 70
    assert result["consumed_minutes"] == 0
    db.session.rollback()


def test_settlement_is_idempotent(browser_student):
    snapshot, now = elapsed_snapshot(browser_student)
    first = settle_historical_reservations(snapshot, now)
    before = get_events(browser_student)
    second = settle_historical_reservations(snapshot, now)
    assert first["created_events"] > 0
    assert second["created_events"] == 0
    assert get_events(browser_student) == before
    db.session.rollback()


def test_verified_partial_study_consumed(browser_student, monkeypatch):
    block = next(row for row in get_blocks(browser_student) if row["block_kind"] == "STUDY")
    start = block["start_at_utc"]
    stop = start + timedelta(minutes=15)
    user = browser_student["user_id"]
    monkeypatch.setattr(timer, "utc_now", lambda: start)
    session = timer.start_study_session(user, block["task_id"], block["approved_block_id"])
    monkeypatch.setattr(timer, "utc_now", lambda: stop)
    timer.apply_timer_event(user, session, "STOP")
    monkeypatch.setattr(progress, "utc_now", lambda: stop)
    progress.confirm_study_progress(user, session, "NOT_COMPLETED")
    snapshot, now = elapsed_snapshot(browser_student)
    result = settle_historical_reservations(snapshot, now)
    assert result["consumed_minutes"] == 15
    assert result["expired_minutes"] == 55
    db.session.rollback()


def test_uncertain_activity_rejected(browser_student, monkeypatch):
    block = next(row for row in get_blocks(browser_student) if row["block_kind"] == "STUDY")
    start = block["start_at_utc"]
    stop = start + timedelta(minutes=15)
    user = browser_student["user_id"]
    monkeypatch.setattr(timer, "utc_now", lambda: start)
    session = timer.start_study_session(user, block["task_id"], block["approved_block_id"])
    monkeypatch.setattr(timer, "utc_now", lambda: stop)
    timer.apply_timer_event(user, session, "STOP")
    monkeypatch.setattr(progress, "utc_now", lambda: stop)
    progress.confirm_study_progress(user, session, "UNKNOWN")
    snapshot, now = elapsed_snapshot(browser_student)
    before = get_events(browser_student)
    with pytest.raises(ValueError, match="reconciliation"):
        settle_historical_reservations(snapshot, now)
    assert get_events(browser_student) == before
    db.session.rollback()


def prepare_elapsed_recovery(student, monkeypatch):
    _, now = elapsed_snapshot(student)
    monkeypatch.setattr(persistence, "utc_now", lambda: now)
    monkeypatch.setattr(approval, "utc_now", lambda: now)
    return generate(student)


def test_approval_settles_historical_capacity(browser_student, monkeypatch):
    proposal_id = prepare_elapsed_recovery(browser_student, monkeypatch)
    approve(browser_student, proposal_id)
    expired = sum(row["affected_minutes"] for row in get_events(browser_student)
                  if row["event_kind"] == "EXPIRED")
    assert expired == 70
    assert proposal(browser_student, proposal_id)["proposal_status"] == "APPROVED"


def test_approval_rolls_back_historical_settlement(browser_student, monkeypatch):
    proposal_id = prepare_elapsed_recovery(browser_student, monkeypatch)
    before = get_events(browser_student)
    version = active_version(browser_student)
    original = approval.settle_historical_reservations
    def fail(*args, **kwargs):
        result = original(*args, **kwargs)
        assert result["created_events"] > 0
        raise RuntimeError("Simulated historical settlement failure")
    monkeypatch.setattr(approval, "settle_historical_reservations", fail)
    with pytest.raises(RuntimeError, match="Simulated historical"):
        approve(browser_student, proposal_id)
    assert get_events(browser_student) == before
    assert active_version(browser_student) == version
    assert proposal(browser_student, proposal_id)["proposal_status"] == "READY"
