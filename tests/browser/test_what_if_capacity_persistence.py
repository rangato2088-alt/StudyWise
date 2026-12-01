from datetime import timedelta
import pytest
from test_what_if_capacity_application import app, students, browser_student, student, scenario, capture, bounds, plan
from test_what_if_persistence import save
from app.extensions import db
from app.services.schedule_persistence_service import execute
from app.services.capacity_accounting_service import get_capacity_segments,get_active_capacity_segments
from app.services.what_if_application_inputs_service import lock_application_inputs
from app.services.what_if_adjustment_service import set_allocation,add_availability_adjustment
from app.services.what_if_capacity_persistence_service import stage_capacity_changes
from test_recovery_approval_service import get_events,active_version


def locked(student,scenario):
    pid=save(student,scenario)
    snap,summary=lock_application_inputs(student['user_id'],pid)
    return snap,plan(snap),summary['comparison']['simulated']['sessions']


def test_unchanged_capacity_staging(student,scenario):
    try:
        snap,p,sessions=locked(student,scenario)
        result=stage_capacity_changes(snap,p,sessions)
        assert not result['created_segment_ids'] and not result['retired_segment_ids']
        assert result['released_minutes']>0
    finally:
        db.session.rollback()


def test_reclassification_preserves_original(student,scenario):
    set_allocation(student['user_id'],scenario,80)
    try:
        snap,p,sessions=locked(student,scenario)
        result=stage_capacity_changes(snap,p,sessions)
        rows=get_capacity_segments(student['user_id'],snap.period_id)
        by_id={r['capacity_segment_id']:r for r in rows}
        assert result['retired_segment_ids'] and len(result['created_segment_ids'])==2
        for old in snap.capacity_segments:
            row=by_id[old['capacity_segment_id']]
            assert row['retired_at_utc'] is not None
            assert all(row[k]==v for k,v in old.items() if k!='retired_at_utc')
        active=get_active_capacity_segments(student['user_id'],snap.period_id)
        assert {r['initial_capacity_kind'] for r in active}=={'NORMAL','RESERVE'}
    finally:
        db.session.rollback()


def test_rollback_preserves_capacity_and_ledger(student,scenario):
    set_allocation(student['user_id'],scenario,80)
    before=(get_capacity_segments(student['user_id'],student['period_id']),get_events(student),active_version(student))
    db.session.rollback()
    try:
        snap,p,sessions=locked(student,scenario)
        stage_capacity_changes(snap,p,sessions)
    finally:
        db.session.rollback()
    assert (get_capacity_segments(student['user_id'],student['period_id']),get_events(student),active_version(student))==before


def test_availability_consent_required(student,scenario):
    _,end=bounds(student,scenario)
    add_availability_adjustment(student['user_id'],scenario,'ADD',end,end+timedelta(hours=1))
    try:
        snap,p,sessions=locked(student,scenario)
        with pytest.raises(ValueError,match='consent'):
            stage_capacity_changes(snap,p,sessions)
    finally:
        db.session.rollback()


def test_changed_capacity_rejected(student,scenario):
    try:
        snap,p,sessions=locked(student,scenario)
        execute('UPDATE capacity_segments SET retired_at_utc=:now WHERE period_id=:period',{'now':snap.captured_at_utc,'period':snap.period_id})
        with pytest.raises(ValueError,match='Capacity changed'):
            stage_capacity_changes(snap,p,sessions)
    finally:
        db.session.rollback()
