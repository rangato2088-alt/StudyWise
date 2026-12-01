from datetime import datetime, timedelta, time
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import pytest
from app.services.recommendation_placement_service import (
    validate_placement, validate_risk_comparison, validate_clean_snapshot,
    validate_evidence, local_time_value, window_signature)

D = datetime(2027,1,3,8)
def block(tid,start,end):
    return tid,D+timedelta(minutes=start),D+timedelta(minutes=end)

def test_earlier_start():
    validate_placement([block(1,60,90)],[block(1,0,30)],target_task=1,latest_start=D)

def test_earlier_start_must_be_achieved():
    with pytest.raises(ValueError):
        validate_placement([block(1,60,90)],[block(1,30,60)],target_task=1,latest_start=D)

def test_earlier_start_cannot_drop_other_task():
    with pytest.raises(ValueError):
        validate_placement([block(1,60,90),block(2,100,130)],[block(1,0,30)],target_task=1,latest_start=D)

def test_earlier_start_cannot_delay_other_task():
    with pytest.raises(ValueError):
        validate_placement([block(1,60,90),block(2,100,130)],[block(1,0,30),block(2,120,150)],target_task=1,latest_start=D)

def test_work_time_gain():
    validate_placement([block(1,60,90)],[block(1,0,30)],preferred_tasks={1},preferred_window=(D,D+timedelta(minutes=30)))

def test_work_time_requires_comparable_task():
    with pytest.raises(ValueError):
        validate_placement([block(2,60,90)],[block(2,0,30)],preferred_tasks={1},preferred_window=(D,D+timedelta(minutes=30)))

def test_work_time_requires_real_gain():
    with pytest.raises(ValueError):
        validate_placement([block(1,0,30)],[block(1,0,30)],preferred_tasks={1},preferred_window=(D,D+timedelta(minutes=30)))

def test_work_time_requires_minimum_gain():
    with pytest.raises(ValueError):
        validate_placement([block(1,60,80)],[block(1,0,20)],preferred_tasks={1},preferred_window=(D,D+timedelta(minutes=30)))

def comparison(before,after):
    return {'baseline':{'risks':{1:before}},'simulated':{'risks':{1:after}}}

def test_deadline_risk_and_workload():
    a=dict(state='AT_RISK',unallocated_minutes=20)
    validate_risk_comparison(comparison(a,dict(state='ON_TRACK',unallocated_minutes=0)))
    with pytest.raises(ValueError): validate_risk_comparison(comparison(a,dict(state='OVERDUE',unallocated_minutes=20)))
    with pytest.raises(ValueError): validate_risk_comparison(comparison(a,dict(state='AT_RISK',unallocated_minutes=21)))

def test_snapshot_security():
    s=SimpleNamespace(user_id=1,active_version={},pending_activity_count=0,adjustments={'allocation':(), 'workload':()})
    validate_clean_snapshot(s,1)
    with pytest.raises(PermissionError): validate_clean_snapshot(s,2)
    s.adjustments['workload']=({},)
    with pytest.raises(ValueError): validate_clean_snapshot(s,1)
    s.adjustments['workload']=(); s.pending_activity_count=1
    with pytest.raises(ValueError): validate_clean_snapshot(s,1)

def test_evidence_security():
    validate_evidence({'work_log_ids':[1,2]},[2,1])
    with pytest.raises(ValueError): validate_evidence({'work_log_ids':[1,2]},[1])
    with pytest.raises(ValueError): validate_evidence({'work_log_ids':[]},[])

def test_local_window_and_mysql_time():
    assert local_time_value(timedelta(hours=13,minutes=30))==time(13,30)
    assert window_signature(D,D+timedelta(minutes=30),ZoneInfo('Asia/Colombo'))==(7,time(13,30),time(14))
    with pytest.raises(ValueError): local_time_value(timedelta(days=1))
    with pytest.raises(ValueError): window_signature(D,D+timedelta(days=1),ZoneInfo('Asia/Colombo'))
