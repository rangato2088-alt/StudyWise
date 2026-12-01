from datetime import timedelta
import pytest
from test_recommendation_readiness import history
from app.services.recommendation_duration_service import analyze_duration as analyze


def dataset():
    h=history()
    for s in h['sessions']:
        s.update(actual_study_minutes=30,work_log_id=s['session_id'])
    for t in h['tasks']:
        t.update(remaining_focus_minutes=0,created_at_utc=h['sessions'][0]['opened_at_utc']-timedelta(days=1))
    # The readiness fixture uses interleaved timestamps; make each task's final log later.
    for i in range(0,10,2):
        a,b=h['sessions'][i:i+2]
        b['opened_at_utc']=a['closed_at_utc']+timedelta(minutes=5)
        b['closed_at_utc']=b['opened_at_utc']+timedelta(minutes=30)
        h['tasks'][i//2]['completed_at_utc']=b['closed_at_utc']
    h['tasks'].append(dict(h['tasks'][0],task_id=99,progress_state='NOT_STARTED',completed_at_utc=None,remaining_focus_minutes=30,deadline_at_utc=None))
    return h


def test_median_and_evidence():
    h=dataset(); h['sessions'][0]['actual_study_minutes']=10
    r=analyze(h)[0]; assert r['task_id']==99 and r['proposed_remaining_focus_minutes']==60
    assert r['relevant_example_count']==5 and len(r['work_log_ids'])==10


def test_insufficient_comparable():
    h=dataset(); h['tasks'][0]['difficulty']=5; assert analyze(h)==()


def test_started_target():
    h=dataset(); h['tasks'][-1]['progress_state']='IN_PROGRESS'; assert analyze(h)==()


def test_no_minor_change_or_reduction():
    h=dataset(); h['tasks'][-1]['remaining_focus_minutes']=55; assert analyze(h)==()
    h['tasks'][-1]['remaining_focus_minutes']=90; assert analyze(h)==()


def test_duplicate_evidence():
    h=dataset(); h['sessions'].append(dict(h['sessions'][0])); assert analyze(h)[0]['proposed_remaining_focus_minutes']==60
    h['sessions'][-1]['actual_study_minutes']=1
    with pytest.raises(ValueError): analyze(h)


def test_overlapping_sessions():
    h=dataset(); h['sessions'][1]['opened_at_utc']=h['sessions'][0]['opened_at_utc']; assert analyze(h)==()


def test_invalid_completion():
    h=dataset(); h['tasks'][0]['remaining_focus_minutes']=1; assert analyze(h)==()


def test_expired_deadline():
    h=dataset(); h['tasks'][-1]['deadline_at_utc']=h['as_of_utc']; assert analyze(h)==()
