"""Regression checks for the focus/review workspace (no database fixtures needed)."""
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import pytest
from jinja2 import Environment, ChoiceLoader, DictLoader, FileSystemLoader, select_autoescape
from app.algorithms.study_timer import StudyTimer, TimerEvent
from app.algorithms.break_reminder import BreakReminder
from app.algorithms.focus_capacity import StudyPattern

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 11, 28, 8)
def event(kind, minutes):
    return TimerEvent(kind, NOW + timedelta(minutes=minutes))

def test_early_break_retains_actual_focus_and_restarts_cycle():
    events = [event('START',0),event('START_BREAK',15),event('END_BREAK',20)]
    now = NOW+timedelta(minutes=30)
    totals = StudyTimer.calculate(events, now=now)
    status = BreakReminder.calculate(events,StudyPattern(25,5),now=now)
    assert (totals.study_minutes,totals.break_minutes,totals.paused_minutes)==(25,5,0)
    assert status.focus_remaining_seconds==15*60

def test_pause_keeps_same_cycle_and_excludes_pause_from_focus():
    events=[event('START',0),event('PAUSE',15),event('RESUME',20)]
    now=NOW+timedelta(minutes=22)
    totals=StudyTimer.calculate(events,now=now)
    status=BreakReminder.calculate(events,StudyPattern(25,5),now=now)
    assert (totals.study_minutes,totals.paused_minutes,totals.break_minutes)==(17,5,0)
    assert status.focus_remaining_seconds==8*60

def test_stopped_session_does_not_accumulate_time():
    events=[event('START',0),event('PAUSE',15),event('STOP',20)]
    totals=StudyTimer.calculate(events,now=NOW+timedelta(hours=2))
    assert (totals.state,totals.study_minutes,totals.paused_minutes)==('STOPPED',15,5)

@pytest.mark.parametrize('name',['study_timer/index','study_timer/session','study_progress/index','study_progress/review'])
def test_focus_template_syntax(name):
    source=(ROOT/'app/templates'/f'{name}.html').read_text(encoding='utf-8')
    Environment().parse(source)
    assert 'focus_v4.css' in source
    assert 'focus_workspace.css' in source

def render_review(**kwargs):
    env=Environment(loader=ChoiceLoader([DictLoader({'base.html':'{% block content %}{% endblock %}'}),FileSystemLoader(ROOT/'app/templates')]),autoescape=select_autoescape(['html']))
    env.globals.update(url_for=lambda endpoint,**values:'/mock/'+endpoint,csrf_token=lambda:'test-token',request=SimpleNamespace(blueprint='study_progress',script_root=''))
    review=dict(title='Java test',session_id=1,actual_study_minutes=15,actual_break_minutes=5,actual_paused_minutes=2,remaining_focus_minutes=120,recovery=dict(requires_review=False,reasons=[]),can_confirm=True,existing_log=None)
    review.update(kwargs.pop('review_overrides',{}))
    return env.get_template('study_progress/review.html').render(review=review,**kwargs)

def test_review_repopulates_invalid_submission_without_injecting_markup():
    html=render_review(form_data={'outcome':'PARTIAL','remaining_minutes':'0','student_note':'<script>alert(1)</script>'})
    assert 'value="PARTIAL" checked' in html
    assert 'value="0"' in html
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in html
    assert 'test-token' in html

def test_uncertain_review_only_offers_unknown():
    html=render_review(review_overrides={'recovery':{'requires_review':True,'reasons':['Long pause']}})
    from html.parser import HTMLParser
    class Inputs(HTMLParser):
        def __init__(self): super().__init__(); self.outcomes={}
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag=='input' and a.get('name')=='outcome': self.outcomes[a['value']]=a
    parser=Inputs();parser.feed(html)
    assert all('disabled' in parser.outcomes[k] for k in ['COMPLETED','PARTIAL','NOT_COMPLETED'])
    assert 'disabled' not in parser.outcomes['UNKNOWN']
    assert 'checked' in parser.outcomes['UNKNOWN']

def test_confirmed_review_has_no_confirmation_form():
    html=render_review(review_overrides={'can_confirm':False,'existing_log':{'outcome':'PARTIAL','verification_state':'VERIFIED','student_note':'Saved'}})
    assert 'id="progress-form"' not in html
    assert 'Progress recorded successfully' in html
    assert 'Check calendar &amp; recovery' in html
