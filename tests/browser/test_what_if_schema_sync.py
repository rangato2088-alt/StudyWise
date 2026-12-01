from dataclasses import replace
import pytest
from test_what_if_capacity_application import app, students, browser_student, student, scenario, capture, plan
from app.extensions import db
from app.services.capacity_accounting_service import get_capacity_segments, get_active_capacity_segments, get_original_capacity
from app.services.schedule_persistence_service import execute, utc_now
from app.services.what_if_snapshot_service import freeze
from app.services.what_if_capacity_application_service import validate_future_reservation_provenance


def test_retired_capacity_is_historical_only(student, scenario):
    uid, pid = student['user_id'], student['period_id']
    original = get_capacity_segments(uid, pid)
    assert original
    try:
        execute('UPDATE capacity_segments SET retired_at_utc=:now WHERE period_id=:pid', {'now':utc_now(),'pid':pid})
        assert len(get_capacity_segments(uid,pid)) == len(original)
        assert not get_active_capacity_segments(uid,pid)
        assert get_original_capacity(uid,pid)['normal_minutes'] == 0
        assert get_original_capacity(uid,pid)['reserve_minutes'] == 0
    finally:
        db.session.rollback()
    assert get_capacity_segments(uid,pid) == original


def test_planner_ignores_retired_overlap(student, scenario):
    snap = capture(student, scenario)
    historical = dict(snap.capacity_segments[0])
    historical['capacity_segment_id'] = max(r['capacity_segment_id'] for r in snap.capacity_segments)+1
    historical['retired_at_utc'] = snap.captured_at_utc
    altered = replace(snap, capacity_segments=freeze([*snap.capacity_segments,historical]))
    assert plan(altered) == plan(snap)


def test_future_reservation_cannot_reference_retired_segment(student, scenario):
    snap = capture(student, scenario)
    try:
        execute('UPDATE capacity_segments SET retired_at_utc=:now WHERE period_id=:pid', {'now':utc_now(),'pid':snap.period_id})
        with pytest.raises(ValueError,match='provenance'):
            validate_future_reservation_provenance(snap)
    finally:
        db.session.rollback()
