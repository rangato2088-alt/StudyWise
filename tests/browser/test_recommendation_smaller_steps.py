from datetime import timedelta
import pytest
from test_recommendation_earlier_start import inputs
from app.services.recommendation_smaller_steps_service import analyze_smaller_steps as analyze


def setup():
    h,_,_=inputs(); t=h['tasks'][-1]; now=h['as_of_utc']
    t.update(unit_kind='STANDALONE',splitting_allowed=True,remaining_focus_minutes=95,created_at_utc=now-timedelta(days=5))
    events=[dict(event_id=i,user_id=h['user_id'],task_id=t['task_id'],event_kind='EXPLICIT_POSTPONEMENT',postponed_at_utc=now-timedelta(days=i+1)) for i in range(3)]
    return h,t,events


def test_breakdown():
    h,t,e=setup(); r=analyze(h,e)[0]; assert r['target_task_id']==t['task_id']; assert sum(i['suggested_focus_minutes'] for i in r['items'])==95; assert len(r['items'])==4

def test_insufficient_events():
    h,t,e=setup(); assert analyze(h,e[:2])==()

def test_duplicate_timestamp():
    h,t,e=setup(); e[2]['postponed_at_utc']=e[0]['postponed_at_utc']; assert analyze(h,e)==()

def test_foreign_event():
    h,t,e=setup(); e[0]['user_id']=-1
    with pytest.raises(ValueError): analyze(h,e)

def test_missed_not_postponed():
    h,t,e=setup(); e[0]['event_kind']='MISSED'; assert analyze(h,e)==()

def test_started_or_unsplittable():
    h,t,e=setup(); t['progress_state']='IN_PROGRESS'; assert analyze(h,e)==(); t['progress_state']='NOT_STARTED'; t['splitting_allowed']=False; assert analyze(h,e)==()

def test_future_event():
    h,t,e=setup(); e[0]['postponed_at_utc']=h['as_of_utc']+timedelta(days=1); assert analyze(h,e)==()

def test_global_readiness():
    h,t,e=setup(); h['sessions']=[]; assert analyze(h,e)==()
