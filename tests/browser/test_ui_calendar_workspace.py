from pathlib import Path
from jinja2 import Environment, FileSystemLoader
import pytest
ROOT=Path(__file__).resolve().parents[2]
ENV=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=True)
ENV.globals.update(url_for=lambda endpoint,**kw:'/test/'+endpoint,csrf_token=lambda:'test-csrf')
def render(blocks):
    return ENV.get_template('schedules/_calendar.html').module.calendar_blocks(blocks)
def block(kind='STUDY',**kw):
    return dict(dict(local_date='2026-12-01',date_label='Tuesday',block_kind=kind,start_label='08:00',end_label='08:25',title='Algorithms',duration_minutes=25),**kw)
@pytest.mark.parametrize('marker',['data-cal-prev','data-cal-next','data-cal-today','data-cal-view','data-cal-kind'])
def test_controls(marker):
    assert marker in render([block()])
def test_date_and_kind():
    html=render([block('BREAK'),block('RESERVE')]);assert 'data-cal-day="2026-12-01"' in html and 'data-cal-block="break"' in html and 'data-cal-block="reserve"' in html
def test_start_form_preserved():
    html=render([block(approved_block_id=1,can_start=True,task_id=2,event_uuid='abc')]);assert 'study_timer.start' in html and 'test-csrf' in html and 'abc' in html
def test_lock_preserved():
    html=render([block(is_locked=True,can_change_lock=True,approved_block_id=1)]);assert 'data-cal-locked="yes"' in html and 'UNLOCK' in html and 'schedules.change_calendar_lock' in html
def test_empty():
    assert 'No scheduled sessions' in render([])
def test_proposal_has_no_mutation_controls():
    html=render([block()]);assert 'calendar-start-form' not in html and 'calendar-lock-form' not in html
