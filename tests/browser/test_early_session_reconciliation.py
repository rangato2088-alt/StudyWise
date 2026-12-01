"""MySQL integration regression tests using the existing disposable student fixture."""
from datetime import timedelta
import pytest
from test_what_if_snapshot import app, students, browser_student, student, scenario
from test_recovery_approval_service import active_version, get_events, get_blocks, approve
from test_recovery_persistence_service import save
from app.services import study_timer_service as timer, study_progress_service as progress
from app.services.recovery_snapshot_service import get_recovery_snapshot
from app.services.what_if_adjustment_service import set_allocation
from app.services.what_if_persistence_service import save_scenario_preview
from app.services.schedule_persistence_service import execute, utc_now
from app.extensions import db


def early_study(student, monkeypatch, outcome, remaining=None):
    block = next(row for row in get_blocks(student) if row['block_kind']=='STUDY')
    stop = utc_now() - timedelta(seconds=1)
    start = stop - timedelta(minutes=10)
    assert stop < block['start_at_utc']
    uid = student['user_id']
    monkeypatch.setattr(timer,'utc_now',lambda:start)
    session = timer.start_study_session(uid,block['task_id'],block['approved_block_id'])
    monkeypatch.setattr(timer,'utc_now',lambda:stop)
    timer.apply_timer_event(uid,session,'STOP')
    monkeypatch.setattr(progress,'utc_now',lambda:stop)
    kwargs = {} if remaining is None else {'remaining_minutes':remaining}
    progress.confirm_study_progress(uid,session,outcome,**kwargs)
    return block,session


def history(session):
    return dict(execute('''SELECT ws.*, wl.actual_study_minutes, wl.verification_state,
        wl.remaining_work_minutes_after FROM work_sessions ws JOIN work_logs wl
        ON wl.session_id=ws.session_id WHERE ws.session_id=:id''',{'id':session}).mappings().one())


@pytest.mark.parametrize('outcome,remaining', [('PARTIAL',40),('COMPLETED',None),('NOT_COMPLETED',None)])
def test_recovery_approved_after_early_study(student, monkeypatch, outcome, remaining):
    block,session = early_study(student,monkeypatch,outcome,remaining)
    original_history = history(session)
    old_version = active_version(student)
    snap = get_recovery_snapshot(student['user_id'],student['period_id'])
    assert snap['can_generate_recovery']
    assert any(x['approved_block_id']==block['approved_block_id'] and x['activity_reviewed'] for x in snap['used_future'])
    proposal = save(student)
    new_version = approve(student,proposal)
    assert new_version != old_version
    assert history(session)==original_history
    events = [e for e in get_events(student) if e['approved_block_id']==block['approved_block_id']]
    assert [e['event_kind'] for e in events]==['RESERVED','RELEASED']
    assert events[0]['affected_minutes']==events[1]['affected_minutes']
    remaining_now = execute('SELECT remaining_focus_minutes FROM executable_tasks WHERE task_id=:id',{'id':block['task_id']}).scalar_one()
    assert remaining_now == (0 if outcome=='COMPLETED' else 40 if outcome=='PARTIAL' else 60)
    new_study = [r for r in get_blocks(student) if r['version_id']==new_version and r['block_kind']=='STUDY']
    assert sum(int((r['end_at_utc']-r['start_at_utc']).total_seconds()//60) for r in new_study)<=remaining_now


def test_what_if_saved_after_review_without_live_calendar_write(student, scenario, monkeypatch):
    block,session = early_study(student,monkeypatch,'PARTIAL',40)
    old_history=history(session)
    set_allocation(student['user_id'],scenario,70)
    before=(active_version(student),[dict(x) for x in get_events(student)],[dict(x) for x in get_blocks(student)])
    assert save_scenario_preview(student['user_id'],scenario)>0
    after=(active_version(student),[dict(x) for x in get_events(student)],[dict(x) for x in get_blocks(student)])
    assert before==after and history(session)==old_history


def test_uncertain_early_review_still_blocks(student, scenario, monkeypatch):
    block,session=early_study(student,monkeypatch,'UNKNOWN')
    before=(active_version(student),[dict(x) for x in get_events(student)])
    with pytest.raises(ValueError):
        save_scenario_preview(student['user_id'],scenario)
    with pytest.raises(ValueError):
        save(student)
    db.session.rollback()
    assert before==(active_version(student),[dict(x) for x in get_events(student)])
