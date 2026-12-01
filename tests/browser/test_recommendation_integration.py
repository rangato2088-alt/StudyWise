"""MySQL transaction integration; synthetic evidence, never real payments."""
from datetime import timedelta
import pytest
from test_recommendation_mysql_checks import app, students, browser_student, evidence, paid
from app.extensions import db
from app.services.schedule_persistence_service import execute, utc_now
from app.services import recommendation_application_service as svc
from app.services.recommendation_split_application_service import split_snapshot

KINDS = ('DURATION','PERCENTAGE','WORK_TIME','EARLIER_START','SMALLER_STEPS')


def seed(uid, kind):
    now = utc_now()
    p = dict(uid=uid, now=now, start=now.date()-timedelta(days=20), end=now.date(), kind=kind)
    eid = execute('''INSERT INTO recommendation_readiness_evaluations
        (user_id,evaluated_at_utc,history_start_date,history_end_date,elapsed_eligible_days,distinct_active_dates,verified_work_session_count,global_ready)
        VALUES (:uid,:now,:start,:end,20,5,10,1)''',p).lastrowid
    p['eid']=eid
    execute('''INSERT INTO recommendation_type_readiness (readiness_evaluation_id,recommendation_type,relevant_example_count,type_ready)
        VALUES (:eid,:kind,5,1)''',p)
    return execute('''INSERT INTO recommendations (readiness_evaluation_id,recommendation_type,generated_at_utc,evidence_start_date,evidence_end_date,evidence_record_count,reason)
        VALUES (:eid,:kind,:now,:start,:end,5,'Synthetic transaction test')''',p).lastrowid


def state(rid):
    return execute('SELECT recommendation_state,applied_schedule_proposal_id FROM recommendations WHERE recommendation_id=:r',dict(r=rid)).mappings().one()


def active(student):
    return execute('SELECT version_id FROM approved_schedule_versions WHERE period_id=:p AND superseded_at_utc IS NULL',dict(p=student['period_id'])).scalar_one()


def workload(tid):
    return execute('SELECT remaining_focus_minutes FROM executable_tasks WHERE task_id=:t',dict(t=tid)).scalar_one()


@pytest.mark.parametrize('kind', KINDS)
def test_unpaid_preview_rejected(evidence, browser_student, kind):
    uid,_=evidence
    old=active(browser_student)
    rid=seed(uid,kind)
    with pytest.raises(PermissionError):
        svc.create_duration_preview(uid,rid)
    assert active(browser_student)==old
    assert execute('SELECT COUNT(*) FROM recommendations WHERE recommendation_id=:r',dict(r=rid)).scalar_one()==0


def preview(evidence, student, monkeypatch, kind):
    uid,now=evidence
    paid(uid,now)
    rid=seed(uid,kind)
    tid=student['task_id']
    original=workload(tid)
    if kind=='DURATION':
        monkeypatch.setattr(svc,'validate_duration',lambda u,r:(tid,original+10))
    elif kind=='PERCENTAGE':
        monkeypatch.setattr(svc,'validate_percentage',lambda u,r,s:90)
    elif kind=='SMALLER_STEPS':
        items=tuple(dict(step_order=i,suggested_step_title=f'Test step {i}',suggested_focus_minutes=m) for i,m in enumerate((original//2,original-original//2),1))
        def load(u,r,s):
            transformed,ids=split_snapshot(s,tid,items)
            return transformed,ids,items
        monkeypatch.setattr(svc,'load_split',load)
    # Suppress ONLY preview commit: keep all synthetic records in the fixture's
    # rollback-only transaction. Real SQL, scheduler, locks and approval run.
    with monkeypatch.context() as patch:
        patch.setattr(db.session(),'commit',db.session().flush)
        from app.services.planning_period_service import activate_planning_period
        activate_planning_period(uid,student['period_id'])
        pid=svc.create_duration_preview(uid,rid)
    assert state(rid)['recommendation_state']=='PREVIEWED'
    assert workload(tid)==original
    return uid,rid,pid,original


@pytest.mark.parametrize('kind',('DURATION','PERCENTAGE','SMALLER_STEPS'))
def test_stage_real_calendar(evidence,browser_student,monkeypatch,kind):
    old=active(browser_student)
    uid,rid,pid,original=preview(evidence,browser_student,monkeypatch,kind)
    assert active(browser_student)==old
    version=svc.stage_duration_approval(uid,pid)
    assert version!=old and active(browser_student)==version
    assert state(rid)['recommendation_state']=='APPLIED'
    assert state(rid)['applied_schedule_proposal_id']==pid
    assert execute('SELECT proposal_status FROM schedule_proposals WHERE proposal_id=:p',dict(p=pid)).scalar_one()=='APPROVED'
    tid=browser_student['task_id']
    if kind=='DURATION':
        assert workload(tid)==original+10
    elif kind=='PERCENTAGE':
        assert execute('SELECT allocation_percent FROM planning_periods WHERE period_id=:p',dict(p=browser_student['period_id'])).scalar_one()==90
        assert workload(tid)==original
    else:
        rows=execute('''SELECT e.task_id,e.unit_kind,e.remaining_focus_minutes FROM executable_tasks e
            JOIN executable_tasks original ON original.main_task_id=e.main_task_id WHERE original.task_id=:t ORDER BY e.task_id''',dict(t=tid)).mappings().all()
        assert len(rows)==2 and all(r['unit_kind']=='SUBTASK' for r in rows)
        assert sum(r['remaining_focus_minutes'] for r in rows)==original
        assert execute('SELECT COUNT(*) FROM task_dependencies WHERE predecessor_task_id=:a AND successor_task_id=:b',dict(a=tid,b=rows[1]['task_id'])).scalar_one()==1
    with pytest.raises(ValueError):
        svc.stage_duration_approval(uid,pid)
    db.session.rollback()
    assert active(browser_student)==old
    assert workload(tid)==original


def test_refund_blocks_approval(evidence,browser_student,monkeypatch):
    old=active(browser_student)
    uid,rid,pid,original=preview(evidence,browser_student,monkeypatch,'DURATION')
    execute('''UPDATE payment_transactions p JOIN checkout_sessions c ON c.checkout_id=p.checkout_id
        SET p.payment_status='REFUNDED' WHERE c.user_id=:u AND p.provider_name='TEST_ONLY' ''',dict(u=uid))
    with pytest.raises(PermissionError):
        svc.stage_duration_approval(uid,pid)
    assert active(browser_student)==old
    assert workload(browser_student['task_id'])==original
    assert state(rid)['recommendation_state']=='PREVIEWED'


def test_approval_failure_rolls_back(evidence,browser_student,monkeypatch):
    old=active(browser_student)
    uid,rid,pid,original=preview(evidence,browser_student,monkeypatch,'DURATION')
    real=svc.execute
    def fail(sql,params):
        if sql.startswith("UPDATE recommendations SET recommendation_state='APPLIED'"):
            raise RuntimeError('Injected final-write failure')
        return real(sql,params)
    monkeypatch.setattr(svc,'execute',fail)
    with pytest.raises(RuntimeError,match='Injected final-write failure'):
        svc.stage_duration_approval(uid,pid)
    db.session.rollback()
    assert active(browser_student)==old
    assert workload(browser_student['task_id'])==original
    assert execute('SELECT COUNT(*) FROM schedule_proposals WHERE proposal_id=:p',dict(p=pid)).scalar_one()==0
