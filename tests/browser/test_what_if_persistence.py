import pytest
from test_what_if_comparison import app, students, browser_student, student, scenario, hypothetical, study_block
from test_what_if_scenario_management import revision, get
from test_recovery_approval_service import active_version, get_events
from app.extensions import db
from app.services.schedule_persistence_service import execute
from app.services.what_if_persistence_service import save_scenario_preview, get_scenario_preview
from app.services.what_if_adjustment_service import set_task_workload
from app.services.what_if_scenario_service import discard_scenario
from app.services.schedule_lock_service import lock_schedule_block
from app.services import what_if_persistence_service as service


def save(student, scenario):
    return save_scenario_preview(student['user_id'],scenario)


def read(student, pid):
    return get_scenario_preview(student['user_id'],pid)


def test_saved_preview(student,scenario):
    r=read(student,save(student,scenario))
    assert r['proposal_status']=='READY' and not r['is_stale']
    assert r['summary']['comparison']['capacity_mode']=='PROJECTED_ONLY'
    assert get(student,scenario)['scenario_status']=='PREVIEWED'


def test_persists_after_session_removal(student,scenario):
    pid=save(student,scenario)
    db.session.remove()
    assert read(student,pid)['scenario_id']==scenario


def test_hypothetical_ids_saved(student,scenario):
    hid=hypothetical(student,scenario)
    r=read(student,save(student,scenario))
    assert any(x['after'] and x['after']['hypothetical_task_id']==hid for x in r['summary']['comparison']['risk_changes'])
    assert execute('SELECT COUNT(*) FROM proposal_blocks WHERE proposal_id=:id',{'id':r['proposal_id']}).scalar_one()==0


def test_regeneration_stales_old(student,scenario):
    first=save(student,scenario)
    second=save(student,scenario)
    assert first!=second and read(student,first)['is_stale']
    assert not read(student,second)['is_stale']


def test_adjustment_stales_preview(student,scenario):
    pid=save(student,scenario)
    set_task_workload(student['user_id'],scenario,student['task_id'],90)
    assert read(student,pid)['is_stale']


def test_discard_stales_preview(student,scenario):
    pid=save(student,scenario)
    discard_scenario(student['user_id'],scenario)
    assert read(student,pid)['is_stale']


def test_foreign_preview_hidden(student,scenario,students):
    pid=save(student,scenario)
    assert get_scenario_preview(students[1],pid) is None
    with pytest.raises(ValueError):
        save_scenario_preview(students[1],scenario)


def test_revision_stales_preview(student,scenario):
    pid=save(student,scenario)
    execute('UPDATE planning_periods SET input_revision=input_revision+1 WHERE period_id=:id',{'id':student['period_id']})
    db.session.commit()
    assert read(student,pid)['is_stale']


def test_lock_change_stales_preview(student,scenario):
    pid=save(student,scenario)
    lock_schedule_block(student['user_id'],study_block(student)['approved_block_id'])
    assert read(student,pid)['is_stale']


def test_real_data_isolation(student,scenario):
    before=(revision(student),active_version(student),get_events(student))
    save(student,scenario)
    assert (revision(student),active_version(student),get_events(student))==before


def test_rollback_preserves_old_preview(student,scenario,monkeypatch):
    pid=save(student,scenario)
    original=service.execute
    def fail(sql,parameters=None):
        result=original(sql,parameters)
        if 'INSERT INTO schedule_proposals' in sql:
            raise RuntimeError('simulated failure')
        return result
    monkeypatch.setattr(service,'execute',fail)
    with pytest.raises(RuntimeError):
        save(student,scenario)
    assert not read(student,pid)['is_stale']


def test_discarded_cannot_regenerate(student,scenario):
    discard_scenario(student['user_id'],scenario)
    with pytest.raises(ValueError):
        save(student,scenario)
