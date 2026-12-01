from datetime import datetime,timedelta
from types import SimpleNamespace
import pytest
from app.services import recommendation_multi_persistence_service as s

@pytest.fixture
def data(monkeypatch):
    now=datetime(2026,11,27,8); start=now+timedelta(days=1); end=start+timedelta(hours=2)
    h=dict(user_id=7,as_of_utc=now,timezone_name='UTC',history_start_date=now.date()-timedelta(days=15),history_end_date=now.date(),sessions=[dict(work_log_id=11)],tasks=[dict(task_id=2)],completed_periods=[dict(period_id=1,review_id=33)])
    a=dict(allowed=True,consent_id=3,entitlement_id=4)
    r=dict(h,global_ready=True,types={k:dict(type_ready=True,relevant_example_count=5,reason='ready') for k in ('WORK_TIME','DURATION','PERCENTAGE','EARLIER_START','SMALLER_STEPS')})
    snap=SimpleNamespace(user_id=7,period_id=2,input_revision=4,availability=[dict(start_at_utc=start,end_at_utc=end)],approved_blocks=[dict(block_kind='STUDY',task_id=2,start_at_utc=start+timedelta(hours=1))])
    w=dict(start_at_utc=start,end_at_utc=end,preferred_count=3,work_log_ids=(11,),reason='work',limitation='advisory')
    e=dict(task_id=2,proposed_start_at_utc=start,work_log_ids=(11,),reason='earlier',limitation='advisory')
    p=dict(recommended_percent=80,period_id=2,input_revision=4,period_evidence_ids=(1,),reason='allocation',options={i:dict(valid=True,metrics=dict(unscheduled_focus_minutes=0,normal_minutes=i,reserve_minutes=100-i)) for i in (70,80,90,100)})
    calls=[]
    monkeypatch.setattr(s,'lock_student',lambda uid:None)
    monkeypatch.setattr(s,'collect_authorized_history',lambda uid:dict(history=h,access=a))
    monkeypatch.setattr(s,'evaluate_history_readiness',lambda h:r)
    monkeypatch.setattr(s,'load_locked_snapshot',lambda uid,sid:snap)
    monkeypatch.setattr(s,'analyze_work_time',lambda *args:w)
    monkeypatch.setattr(s,'analyze_earlier_start',lambda *args:(e,))
    monkeypatch.setattr(s,'analyze_percentage',lambda *args:p)
    def execute(sql,params):
        calls.append((sql,params));return SimpleNamespace(lastrowid=len(calls))
    monkeypatch.setattr(s,'execute',execute)
    return h,a,r,snap,w,e,p,calls

def test_three_types(data):
    *_,calls=data
    assert len(s.stage_multi_recommendations(7,1))==3
    assert sum('INSERT INTO recommendation_percentage_options' in q for q,_ in calls)==4
    assert any('recommendation_period_evidence' in q and p['review']==33 for q,p in calls)
    assert sum('recommendation_work_log_evidence' in q for q,_ in calls)==2

def test_denied(data):
    data[1]['allowed']=False
    with pytest.raises(PermissionError): s.stage_multi_recommendations(7,1)
    assert not data[-1]

def test_foreign_snapshot(data):
    data[3].user_id=8
    with pytest.raises(ValueError): s.stage_multi_recommendations(7,1)
    assert not data[-1]

def test_foreign_log(data):
    data[4]['work_log_ids']=(99,)
    with pytest.raises(ValueError): s.stage_multi_recommendations(7,1)
    assert not data[-1]

def test_foreign_review_period(data):
    data[6]['period_evidence_ids']=(99,)
    with pytest.raises(ValueError): s.stage_multi_recommendations(7,1)
    assert not data[-1]

def test_infeasible_option(data):
    data[6]['options'][70]['valid']=False
    assert len(s.stage_multi_recommendations(7,1))==2
    assert not any('recommendation_percentage_options' in q for q,_ in data[-1])

def test_not_ready(data):
    data[2]['global_ready']=False
    assert s.stage_multi_recommendations(7,1)==() and not data[-1]

def test_foreign_task(data):
    data[5]['task_id']=99
    with pytest.raises(ValueError): s.stage_multi_recommendations(7,1)
    assert not data[-1]
