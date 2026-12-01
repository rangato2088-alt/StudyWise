from dataclasses import replace
from datetime import timedelta
import pytest
from test_what_if_capacity import app, students, browser_student, student, scenario, capture, bounds
from test_what_if_persistence import save, study_block
from test_what_if_scenario_management import revision
from test_recovery_approval_service import get_events, active_version
from app.extensions import db
from app.services.schedule_persistence_service import execute
from app.services.what_if_adjustment_service import set_allocation, add_availability_adjustment, add_missed_block
from app.services.what_if_application_inputs_service import lock_application_inputs
from app.services.what_if_snapshot_service import freeze
from app.services.what_if_capacity_application_service import (build_capacity_application_plan as plan,
    validate_planned_placements, validate_future_reservation_provenance)


def minutes(segments,kind):
    return sum((s.end-s.start).total_seconds()/60 for s in segments if s.kind==kind)


def test_unchanged_segments(student,scenario):
    snap=capture(student,scenario)
    p=plan(snap)
    assert p.retained_segment_ids==tuple(sorted(r['capacity_segment_id'] for r in snap.capacity_segments))
    assert not p.retired_segment_ids and not p.new_segments and not p.requires_repreview


def test_explicit_allocation_reclassification(student,scenario):
    set_allocation(student['user_id'],scenario,80)
    p=plan(capture(student,scenario))
    assert p.allocation_changed and p.retired_segment_ids
    assert minutes(p.future_segments,'NORMAL')==144
    assert minutes(p.future_segments,'RESERVE')==36
    assert not p.requires_repreview


def test_add_preserves_existing_segment(student,scenario):
    _,end=bounds(student,scenario)
    add_availability_adjustment(student['user_id'],scenario,'ADD',end,end+timedelta(hours=1))
    p=plan(capture(student,scenario))
    assert not p.retired_segment_ids and p.requires_availability_consent
    assert minutes(p.new_segments,'NORMAL')==60
    assert p.requires_repreview  # adjacent old/new boundary cannot be silently merged


def test_remove_retires_but_does_not_delete(student,scenario):
    start,end=bounds(student,scenario)
    add_availability_adjustment(student['user_id'],scenario,'REMOVE',start+timedelta(hours=1),start+timedelta(hours=2))
    snap=capture(student,scenario)
    p=plan(snap)
    assert p.retired_segment_ids and minutes(p.future_segments,'NORMAL')==120
    assert capture(student,scenario).capacity_segments==snap.capacity_segments


def test_missed_requires_availability_consent(student,scenario):
    b=study_block(student)
    add_missed_block(student['user_id'],scenario,b['approved_block_id'])
    p=plan(capture(student,scenario))
    assert p.requires_availability_consent
    assert all(s.end<=b['start_at_utc'] or s.start>=b['end_at_utc'] for s in p.future_segments)


def test_no_silent_reclassification(student,scenario):
    snap=capture(student,scenario)
    start,end=bounds(student,scenario)
    original=dict(snap.capacity_segments[0])
    # Synthetic original reserve provenance after an earlier policy decision.
    altered=replace(snap,capacity_segments=freeze([{**original,'initial_capacity_kind':'RESERVE'}]))
    p=plan(altered)
    assert minutes(p.future_segments,'RESERVE')==180
    assert not p.allocation_changed and p.requires_repreview


def test_cross_segment_placement_rejected(student,scenario):
    _,end=bounds(student,scenario)
    add_availability_adjustment(student['user_id'],scenario,'ADD',end,end+timedelta(hours=1))
    snap=capture(student,scenario)
    p=plan(snap)
    with pytest.raises(ValueError,match='provenance'):
        validate_planned_placements(p,[{'kind':'STUDY','projected_capacity_kind':'NORMAL',
          'start_at_utc':end-timedelta(minutes=5),'end_at_utc':end+timedelta(minutes=5)}],snap.captured_at_utc)


def test_real_reservations_and_isolation(student,scenario):
    pid=save(student,scenario)
    before=(revision(student),active_version(student),get_events(student))
    db.session.rollback()
    try:
        snap,summary=lock_application_inputs(student['user_id'],pid)
        p=plan(snap)
        assert validate_future_reservation_provenance(snap)>0
        validate_planned_placements(p,summary['comparison']['simulated']['sessions'],snap.captured_at_utc)
    finally:
        db.session.rollback()
    assert (revision(student),active_version(student),get_events(student))==before


def test_corrupt_reservation_rejected(student,scenario):
    pid=save(student,scenario)
    try:
        snap,_=lock_application_inputs(student['user_id'],pid)
        b=next(b for b in snap.approved_blocks if b['block_kind']=='STUDY')
        execute('UPDATE capacity_ledger_events SET affected_minutes=affected_minutes+1 WHERE approved_block_id=:id',{'id':b['approved_block_id']})
        with pytest.raises(ValueError,match='provenance'):
            validate_future_reservation_provenance(snap)
    finally:
        db.session.rollback()
