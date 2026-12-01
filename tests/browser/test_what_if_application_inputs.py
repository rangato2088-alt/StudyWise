import pytest
from test_what_if_persistence import app, students, browser_student, student, scenario, hypothetical, save
from test_what_if_scenario_management import revision
from app.extensions import db
from app.services.schedule_persistence_service import execute
from app.services.what_if_adjustment_service import set_task_workload
from app.services.what_if_application_inputs_service import lock_application_inputs, stage_academic_adjustments


def remaining(student):
    return execute('SELECT remaining_focus_minutes FROM executable_tasks WHERE task_id=:id',{'id':student['task_id']}).scalar_one()


def test_workload_staged_and_rolled_back(student,scenario):
    uid=student['user_id']
    set_task_workload(uid,scenario,student['task_id'],90)
    pid=save(student,scenario)
    before=revision(student)
    db.session.rollback()
    try:
        snapshot,_=lock_application_inputs(uid,pid)
        assert stage_academic_adjustments(snapshot)=={}
        assert remaining(student)==90
        assert revision(student)==before+1
    finally:
        db.session.rollback()
    assert remaining(student)==60
    assert revision(student)==before


def test_hypothetical_mapping_rollback(student,scenario):
    hid=hypothetical(student,scenario)
    pid=save(student,scenario)
    try:
        snapshot,_=lock_application_inputs(student['user_id'],pid)
        mapping=stage_academic_adjustments(snapshot)
        tid=mapping[2**64+hid]
        assert 0<tid<2**64
        row=execute('SELECT et.*,mt.user_id FROM executable_tasks et JOIN main_tasks mt ON mt.main_task_id=et.main_task_id WHERE et.task_id=:id',{'id':tid}).mappings().one()
        assert row['user_id']==student['user_id'] and row['progress_state']=='NOT_STARTED'
        assert row['remaining_focus_minutes']==snapshot.adjustments['hypothetical_tasks'][0]['estimated_focus_minutes']
    finally:
        db.session.rollback()
    assert execute('SELECT COUNT(*) FROM executable_tasks WHERE task_id=:id',{'id':tid}).scalar_one()==0


def test_foreign_preview_rejected(student,scenario,students):
    pid=save(student,scenario)
    try:
        with pytest.raises(ValueError):
            lock_application_inputs(students[1],pid)
    finally:
        db.session.rollback()


def test_stale_preview_rejected(student,scenario):
    pid=save(student,scenario)
    set_task_workload(student['user_id'],scenario,student['task_id'],90)
    try:
        with pytest.raises(ValueError):
            lock_application_inputs(student['user_id'],pid)
    finally:
        db.session.rollback()


def test_empty_adjustments_no_revision(student,scenario):
    pid=save(student,scenario)
    before=revision(student)
    db.session.rollback()
    try:
        snapshot,_=lock_application_inputs(student['user_id'],pid)
        assert stage_academic_adjustments(snapshot)=={}
        assert revision(student)==before
    finally:
        db.session.rollback()
