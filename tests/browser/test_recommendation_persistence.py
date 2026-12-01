from datetime import datetime
from types import SimpleNamespace
import pytest
from app.services import recommendation_persistence_service as s


def setup(monkeypatch):
    now=datetime(2026,11,27)
    h=dict(user_id=7,as_of_utc=now,sessions=[dict(work_log_id=11)],tasks=[dict(task_id=2)])
    a=dict(allowed=True,consent_id=3,entitlement_id=4)
    r=dict(user_id=7,evaluated_at_utc=now,history_start_date=now.date(),history_end_date=now.date(),elapsed_eligible_days=14,distinct_active_dates=5,verified_work_session_count=10,global_ready=True,types={k:dict(relevant_example_count=5,type_ready=True,reason='ready') for k in ('DURATION','WORK_TIME','PERCENTAGE','EARLIER_START','SMALLER_STEPS')})
    c=dict(recommendation_type='DURATION',task_id=2,work_log_ids=(11,),proposed_remaining_focus_minutes=90,history_start_date=now.date(),history_end_date=now.date(),reason='median',limitation='recorded focus')
    calls=[]
    monkeypatch.setattr(s,'lock_student',lambda uid:None)
    monkeypatch.setattr(s,'collect_authorized_history',lambda uid:dict(access=a,history=h))
    monkeypatch.setattr(s,'evaluate_history_readiness',lambda history:r)
    monkeypatch.setattr(s,'analyze_duration',lambda history:(c,))
    def execute(sql,params):
        calls.append((sql,params)); return SimpleNamespace(lastrowid=len(calls))
    monkeypatch.setattr(s,'execute',execute)
    return h,a,r,c,calls


def test_stages_evidence(monkeypatch):
    h,a,r,c,calls=setup(monkeypatch)
    assert s.stage_duration_recommendations(7)==(8,)
    assert len(calls)==10
    assert 'recommendation_work_log_evidence' in calls[-1][0]
    assert calls[-1][1]=={'id':8,'log_id':11}


def test_not_ready(monkeypatch):
    h,a,r,c,calls=setup(monkeypatch); r['global_ready']=False
    assert s.stage_duration_recommendations(7)==() and not calls


def test_denied(monkeypatch):
    h,a,r,c,calls=setup(monkeypatch); a['allowed']=False
    with pytest.raises(PermissionError): s.stage_duration_recommendations(7)
    assert not calls


def test_foreign_evidence(monkeypatch):
    h,a,r,c,calls=setup(monkeypatch); c['work_log_ids']=(99,)
    with pytest.raises(ValueError): s.stage_duration_recommendations(7)
    assert not calls


def test_foreign_task(monkeypatch):
    h,a,r,c,calls=setup(monkeypatch); c['task_id']=99
    with pytest.raises(ValueError): s.stage_duration_recommendations(7)
    assert not calls


def test_no_candidate(monkeypatch):
    h,a,r,c,calls=setup(monkeypatch)
    monkeypatch.setattr(s,'analyze_duration',lambda history:())
    assert s.stage_duration_recommendations(7)==() and not calls
