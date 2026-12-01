from pathlib import Path
from datetime import datetime, date
from types import SimpleNamespace
import pytest
from jinja2 import Environment, FileSystemLoader, select_autoescape
ROOT=Path(__file__).resolve().parents[2]
@pytest.fixture
def render():
    env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=select_autoescape(['html']))
    env.globals.update(url_for=lambda endpoint,**kw:'/'+endpoint+'/'+str(kw.get('filename',kw.get('period_id',''))),get_flashed_messages=lambda **kw:[],csrf_token=lambda:'test-csrf')
    def run(**kw):
        data=dict(main_task_count=2,pending_task_count=3,completed_task_count=1,remaining_focus_minutes=135,ready_task_count=2,blocked_task_count=1,calendars=[],upcoming=[],deadlines=[],timezone_name='Asia/Colombo',local_date=date(2026,11,27))
        data.update(kw)
        return env.get_template('dashboard/index.html').render(dashboard=data,g=SimpleNamespace(current_user=SimpleNamespace(user_id=1)),request=SimpleNamespace(blueprint='dashboard',endpoint='dashboard.index',script_root=''))
    return run

def test_dashboard_metrics(render):
    h=render(); assert 'Remaining workload' in h and '2h 15m' in h and 'Blocked tasks' in h

def test_completion_ratio(render): assert 'value="25" max="100"' in render()
def test_empty_completion(render): assert 'value="0" max="100"' in render(pending_task_count=0,completed_task_count=0)
def test_empty_agenda(render): assert 'No upcoming sessions' in render()
def test_today_session(render):
    h=render(upcoming=[dict(title='Research',subtask_title='Outline',local_start=datetime(2026,11,27,9),local_end=datetime(2026,11,27,9,25),period_id=12)])
    assert 'Today' in h and 'Research' in h and '09:25' in h and '/schedules.index/12' in h

def test_overdue_deadline(render):
    h=render(deadlines=[dict(title='Essay',local_deadline=datetime(2026,11,26,12),remaining_minutes=60,overdue=True)])
    assert 'sd-danger' in h and 'Overdue' in h and '60m remaining' in h

def test_escape_task_titles(render):
    h=render(deadlines=[dict(title='<script>alert(1)</script>',local_deadline=datetime(2026,11,26,12),remaining_minutes=60,overdue=True)])
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in h

def test_recovery_warning(render):
    h=render(calendars=[dict(period_id=1,start_date='2026-11-27',end_date='2026-12-03',period_status='ACTIVE',version_id=2,version_number=1,needs_recovery=True,summary={'risk_counts':{'AT_RISK':2}},upcoming_sessions=3)])
    assert 'needs recovery' in h and 'At risk: 2' in h and 'Original reserve capacity' in h

def test_quick_actions(render):
    h=render(); assert all('/'+x+'/' in h for x in ('study_timer.index','study_progress.index','recommendations.index','tasks.index','dependencies.index'))
def test_no_approved_calendar(render):
    h=render(calendars=[dict(period_id=1,start_date='2026-11-27',end_date='2026-12-03',period_status='DRAFT',version_id=None)])
    assert 'No approved schedule yet.' in h
