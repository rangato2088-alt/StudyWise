from datetime import timedelta
import pytest
from test_recommendation_duration import dataset
from app.services.recommendation_earlier_start_service import analyze_earlier_start as analyze


def inputs():
    h=dataset(); now=h['as_of_utc']; t=h['tasks'][-1]
    t.update(deadline_at_utc=now+timedelta(days=5),splitting_allowed=True)
    for row in h['tasks'][:-1]: row['deadline_at_utc']=row['completed_at_utc']
    return h,{99:now+timedelta(days=4,hours=12)},[(now+timedelta(days=2),now+timedelta(days=4))]


def test_candidate():
    h,p,w=inputs(); r=analyze(h,p,w)[0]; assert r['task_id']==99 and r['proposed_start_at_utc']<p[99] and len(r['work_log_ids'])==10

def test_no_availability():
    h,p,w=inputs(); assert analyze(h,p,[])==()

def test_no_pressure():
    h,p,w=inputs()
    for t in h['tasks'][:-1]: t['deadline_at_utc']=t['completed_at_utc']+timedelta(days=2)
    assert analyze(h,p,w)==()

def test_started():
    h,p,w=inputs(); h['tasks'][-1]['progress_state']='IN_PROGRESS'; assert analyze(h,p,w)==()

def test_no_current_placement():
    h,p,w=inputs(); assert analyze(h,{},w)==()

def test_insufficient_examples():
    h,p,w=inputs()
    for t in h['tasks'][:3]: t['difficulty']=5
    assert analyze(h,p,w)==()

def test_conflicting_evidence():
    h,p,w=inputs(); h['sessions'].append(dict(h['sessions'][0],outcome='COMPLETED'))
    with pytest.raises(ValueError): analyze(h,p,w)

def test_too_short_window():
    h,p,w=inputs(); a=w[0][0]; assert analyze(h,p,[(a,a+timedelta(minutes=5))])==()
