from datetime import datetime,timedelta
import pytest
from app.services.recommendation_work_time_service import analyze_work_time


def data():
    now=datetime(2026,11,27,0)
    rows=[]
    for i in range(10):
        start=now-timedelta(days=16-i)+timedelta(hours=8 if i%2==0 else 15)
        rows.append(dict(session_id=i+1,work_log_id=i+101,task_id=i+1,task_type_id=1,unit_kind='STANDALONE',difficulty=3,opened_at_utc=start,closed_at_utc=start+timedelta(minutes=30),local_start_date=start.date(),local_start_hour=start.hour,outcome='COMPLETED' if i%2==0 else 'PARTIAL'))
    return dict(user_id=1,as_of_utc=now,timezone_name='UTC',history_start_date=rows[0]['local_start_date'],history_end_date=now.date(),sessions=rows,tasks=[],completed_periods=[])


def slot(): return [(datetime(2026,11,28,8),datetime(2026,11,28,10))]

def test_recommendation():
    r=analyze_work_time(data(),slot()); assert r['preferred_count']==5 and r['preferred_completed']==5 and r['comparison_completed']==0; assert len(r['work_log_ids'])==10

def test_no_available_window(): assert analyze_work_time(data(),[(datetime(2026,11,28,15),datetime(2026,11,28,17))]) is None

def test_no_difference():
    h=data()
    for r in h['sessions']: r['outcome']='COMPLETED'
    assert analyze_work_time(h,slot()) is None

def test_unlike_tasks():
    h=data()
    for r in h['sessions'][1::2]: r['difficulty']=5
    assert analyze_work_time(h,slot()) is None

def test_insufficient_history():
    h=data(); h['sessions']=h['sessions'][:9]; assert analyze_work_time(h,slot()) is None

def test_clip_window():
    r=analyze_work_time(data(),[(datetime(2026,11,28,5),datetime(2026,11,28,13))]); assert r['start_at_utc'].hour==6 and r['end_at_utc'].hour==12

def test_duplicate_evidence():
    h=data(); h['sessions'].append(h['sessions'][0].copy()); assert analyze_work_time(h,slot())['preferred_count']==5

def test_short_slot(): assert analyze_work_time(data(),[(datetime(2026,11,28,8),datetime(2026,11,28,8,24))]) is None
