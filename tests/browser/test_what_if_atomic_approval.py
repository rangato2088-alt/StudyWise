import pytest
from test_what_if_application_inputs import app, students, browser_student, student, scenario, save, remaining
from test_what_if_scenario_management import get, revision
from test_recovery_approval_service import active_version, get_events
from app.extensions import db
from app.services.schedule_persistence_service import execute
from app.services.what_if_adjustment_service import set_task_workload, set_allocation
from app.services.what_if_atomic_approval_service import stage_scenario_approval


def test_stage_workload_calendar(student,scenario):
    uid=student['user_id']
    set_task_workload(uid,scenario,student['task_id'],90)
    pid=save(student,scenario)
    old=active_version(student)
    db.session.rollback()
    try:
        version=stage_scenario_approval(uid,pid,confirmed=True)
        assert version!=old['version_id'] if isinstance(old,dict) else version!=old
        assert remaining(student)==90
        assert get(student,scenario)['scenario_status']=='APPLIED'
        assert execute('SELECT COUNT(*) FROM approved_schedule_blocks WHERE version_id=:id',{'id':version}).scalar_one()>0
    finally:
        db.session.rollback()
    assert remaining(student)==60
    assert active_version(student)==old
    assert get(student,scenario)['scenario_status']=='PREVIEWED'


def test_stage_allocation(student,scenario):
    set_allocation(student['user_id'],scenario,80)
    pid=save(student,scenario)
    try:
        stage_scenario_approval(student['user_id'],pid,confirmed=True)
        assert execute('SELECT allocation_percent FROM planning_periods WHERE period_id=:id',{'id':student['period_id']}).scalar_one()==80
    finally:
        db.session.rollback()
    assert execute('SELECT allocation_percent FROM planning_periods WHERE period_id=:id',{'id':student['period_id']}).scalar_one()==100


def test_confirmation_required(student,scenario):
    pid=save(student,scenario)
    try:
        with pytest.raises(ValueError,match='Explicit'):
            stage_scenario_approval(student['user_id'],pid)
    finally:
        db.session.rollback()


def test_late_failure_rollback(student,scenario,monkeypatch):
    from app.services import what_if_atomic_approval_service as service
    set_task_workload(student['user_id'],scenario,student['task_id'],90)
    pid=save(student,scenario)
    before=(active_version(student),get_events(student),revision(student))
    db.session.rollback()
    def fail(*args):
        raise RuntimeError('injected reservation failure')
    monkeypatch.setattr(service,'record_approved_capacity_reservations',fail)
    try:
        with pytest.raises(RuntimeError,match='injected'):
            stage_scenario_approval(student['user_id'],pid,confirmed=True)
    finally:
        db.session.rollback()
    assert (active_version(student),get_events(student),revision(student))==before
    assert remaining(student)==60
    assert get(student,scenario)['scenario_status']=='PREVIEWED'
