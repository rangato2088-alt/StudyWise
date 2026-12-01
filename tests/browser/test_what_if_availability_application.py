from datetime import timedelta
import pytest
from test_what_if_capacity_application import app, students, browser_student, student, scenario, bounds, study_block
from test_what_if_persistence import save
from app.extensions import db
from app.services.what_if_adjustment_service import add_availability_adjustment, add_missed_block
from app.services.what_if_atomic_approval_service import stage_scenario_approval
from app.services.availability_occurrence_service import get_availability_occurrences
from app.services.what_if_capacity_service import merge_intervals, subtract_intervals
from app.services.what_if_application_inputs_service import lock_application_inputs
from app.services.what_if_capacity_application_service import build_capacity_application_plan
from app.services.what_if_availability_application_service import stage_availability_changes


def windows(student):
    return merge_intervals((r.start_at_utc,r.end_at_utc) for r in get_availability_occurrences(student['user_id'],student['period_id']))


def test_remove_availability_atomic(student,scenario):
    a,b=bounds(student,scenario)
    cut=(a+timedelta(hours=1),a+timedelta(hours=2))
    add_availability_adjustment(student['user_id'],scenario,'REMOVE',*cut)
    pid=save(student,scenario)
    before=windows(student)
    db.session.rollback()
    try:
        stage_scenario_approval(student['user_id'],pid,confirmed=True,availability_confirmed=True)
        assert windows(student)==subtract_intervals(before,[cut])
    finally:
        db.session.rollback()
    assert windows(student)==before


def test_add_availability_atomic(student,scenario):
    a,b=bounds(student,scenario)
    extra=(b+timedelta(minutes=30),b+timedelta(minutes=90))
    add_availability_adjustment(student['user_id'],scenario,'ADD',*extra)
    pid=save(student,scenario)
    before=windows(student)
    db.session.rollback()
    try:
        stage_scenario_approval(student['user_id'],pid,confirmed=True,availability_confirmed=True)
        assert windows(student)==merge_intervals((*before,extra))
    finally:
        db.session.rollback()
    assert windows(student)==before


def test_missed_availability_staging(student,scenario):
    block=study_block(student)
    add_missed_block(student['user_id'],scenario,block['approved_block_id'])
    pid=save(student,scenario)
    before=windows(student)
    db.session.rollback()
    try:
        snap,_=lock_application_inputs(student['user_id'],pid)
        plan=build_capacity_application_plan(snap)
        stage_availability_changes(snap,plan,confirmed=True)
        assert windows(student)==plan.effective_intervals
    finally:
        db.session.rollback()
    assert windows(student)==before


def test_availability_separate_consent(student,scenario):
    a,b=bounds(student,scenario)
    add_availability_adjustment(student['user_id'],scenario,'REMOVE',a+timedelta(hours=1),a+timedelta(hours=2))
    pid=save(student,scenario)
    try:
        with pytest.raises(ValueError,match='consent'):
            stage_scenario_approval(student['user_id'],pid,confirmed=True)
    finally:
        db.session.rollback()
