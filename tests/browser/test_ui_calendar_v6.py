"""Calendar V6 template tests; all data are synthetic, no database mutations."""
from pathlib import Path
from types import SimpleNamespace
from jinja2 import Environment, FileSystemLoader
import pytest
ROOT=Path(__file__).resolve().parents[2]
ENV=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=True)
ENV.globals.update(url_for=lambda endpoint,**kw: '/static/'+kw['filename'] if endpoint=='static' else '/'+endpoint+'/'+str(kw.get('proposal_id',kw.get('version_id',kw.get('period_id','')))),csrf_token=lambda:'test-csrf',get_flashed_messages=lambda **kw:[])
def block(kind='STUDY', **kw):
    return dict(dict(local_date='2026-12-01',date_label='Tuesday, 01 December 2026',block_kind=kind,start_label='08:00 AM',end_label='08:25 AM',title='Algorithms',duration_minutes=25),**kw)
def render(blocks=None, closed=False, schedule=True):
    return ENV.get_template('schedules/index.html').render(
        g=SimpleNamespace(current_user=SimpleNamespace(display_name='Demo Student')),
        request=SimpleNamespace(blueprint='schedules',endpoint='schedules.index',script_root=''),
        period=SimpleNamespace(period_id=5,start_date='2026-12-01',end_date='2027-01-31',period_status='CLOSED' if closed else 'DRAFT',input_revision=2),
        schedule=SimpleNamespace(version_number=4,needs_recovery=True) if schedule else None,
        proposals=[dict(proposal_id=12,proposal_status='READY',proposal_reason='RECOVERY',source_input_revision=1)],
        history=[dict(version_number=4,version_id=4,superseded_at_utc=None,change_summary='Current schedule'),dict(version_number=3,version_id=3,superseded_at_utc='past',change_summary='Initial schedule')],
        blocks=blocks if blocks is not None else [block()])
def test_history_triggers_and_links():
    html=render(); assert 'data-history-open="schedule-proposals"' in html and 'data-history-open="schedule-versions"' in html
    assert 'id="schedule-proposals"' in html and 'id="schedule-versions"' in html and '/schedules.preview/12' in html
    assert 'Outdated' in html and 'data-state="outdated"' in html
    assert 'restore-version-3' in html and 'restore-version-4' not in html and 'test-csrf' in html
@pytest.mark.parametrize('closed,schedule',[(True,True),(False,False)])
def test_restore_not_available(closed,schedule):
    assert 'data-testid="restore-version-' not in render(closed=closed,schedule=schedule)
def test_dynamic_totals_and_actions():
    html=render([block(approved_block_id=7,can_start=True,task_id=8,event_uuid='uuid',can_change_lock=True,is_locked=True),block('BREAK',duration_minutes=5),block('RESERVE',duration_minutes=15)])
    assert '25m focus · 5m break · 15m reserve' in html and '45m total' in html
    assert 'study_timer.start' in html and 'schedules.change_calendar_lock' in html and 'name="event_uuid"' in html and 'value="UNLOCK"' in html
    assert 'data-cal-search' in html and 'value="month"' in html and 'data-cal-month' in html
    assert 'data-testid="what-if-entry"' in html and 'without altering your calendar' in html
    assert 'data-testid="recovery-generate-form"' in html

def test_no_approved_schedule():
    html=render(schedule=False); assert 'No approved schedule yet' in html and 'schedules.generate' in html and 'data-history-open' in html
