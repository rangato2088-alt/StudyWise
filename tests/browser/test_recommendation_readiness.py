from datetime import datetime, timedelta
import pytest
from app.services.recommendation_readiness_service import evaluate_history_readiness as evaluate


def history():
    now=datetime(2026,11,27,12)
    key=dict(task_type_id=1,unit_kind='STANDALONE',difficulty=3,other_task_type_name=None)
    sessions=[]; tasks=[]
    for i in range(10):
        start=now-timedelta(days=15-i,hours=i%2*6)
        end=start+timedelta(minutes=30)
        sessions.append(dict(key,session_id=i+1,task_id=i//2+1,opened_at_utc=start,closed_at_utc=end,local_start_date=start.date(),local_start_hour=start.hour,outcome='COMPLETED' if i%2 else 'PARTIAL',remaining_work_minutes_after=0 if i%2 else 30))
        if i%2: tasks.append(dict(key,task_id=i//2+1,progress_state='COMPLETED',completed_at_utc=end,deadline_at_utc=end+timedelta(days=1)))
    return dict(user_id=7,as_of_utc=now,history_start_date=sessions[0]['local_start_date'],history_end_date=now.date(),sessions=sessions,tasks=tasks,completed_periods=[{'period_id':1}])


def test_empty():
    h=history(); h.update(sessions=[],tasks=[],completed_periods=[],history_start_date=None)
    r=evaluate(h); assert not r['global_ready']; assert len(r['types'])==5
    assert not any(t['type_ready'] for t in r['types'].values())


def test_global_and_independent_types():
    r=evaluate(history()); assert r['global_ready']
    assert all(r['types'][k]['type_ready'] for k in ('WORK_TIME','DURATION','PERCENTAGE','EARLIER_START'))
    assert not r['types']['SMALLER_STEPS']['type_ready']


def test_elapsed_time_not_registration():
    h=history(); h['as_of_utc']=h['sessions'][0]['opened_at_utc']+timedelta(days=14,seconds=-1)
    assert evaluate(h)['elapsed_eligible_days']==13
    assert not evaluate(h)['global_ready']


def test_duplicate_session_not_counted_twice():
    h=history(); h['sessions']=h['sessions'][:9]+[h['sessions'][0]]
    assert evaluate(h)['verified_work_session_count']==9
    assert not evaluate(h)['global_ready']


def test_comparability_and_distinct_tasks():
    h=history(); h['tasks'][-1]['difficulty']=5
    r=evaluate(h)['types']; assert r['DURATION']['relevant_example_count']==4
    assert not r['DURATION']['type_ready']; assert r['EARLIER_START']['type_ready']


def test_two_windows_required():
    h=history()
    for s in h['sessions']: s['local_start_hour']=9
    assert not evaluate(h)['types']['WORK_TIME']['type_ready']


def test_no_inferred_postponements():
    h=history(); h['tasks'][0]['progress_state']='IN_PROGRESS'
    assert evaluate(h)['types']['SMALLER_STEPS']['relevant_example_count']==0


def test_invalid_threshold():
    with pytest.raises(ValueError): evaluate(history(),min_days=0)
