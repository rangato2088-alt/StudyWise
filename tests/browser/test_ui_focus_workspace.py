from pathlib import Path
import pytest
from jinja2 import Environment
ROOT = Path(__file__).resolve().parents[2]

@pytest.mark.parametrize('name', ['study_timer/index', 'study_timer/session', 'study_progress/index', 'study_progress/review', 'study_history/index', 'study_history/correction', 'study_history/revisions'])
def test_study_workspace_template(name):
    source=(ROOT/'app/templates'/ (name+'.html')).read_text(encoding='utf-8-sig')
    Environment().parse(source)
    assert 'focus_workspace.css' in source
    assert 'aria-label="Study workspace"' in source
    for route in ('study_timer.index','study_progress.index','study_history.index'):
        assert route in source

def test_timer_contract():
    source=(ROOT/'app/templates/study_timer/session.html').read_text(encoding='utf-8-sig')
    for item in ('timer-display','timer-progress','timer-action-form','csrf_token','event_uuid','study_timer.js','focus_workspace.js','sw-focus-mode','STOP','PAUSE','RESUME','START_BREAK','END_BREAK'):
        assert item in source

def test_verified_history():
    source=(ROOT/'app/templates/study_history/index.html').read_text(encoding='utf-8-sig')
    assert 'stats.verified_focus_minutes' in source and 'stats.verified_break_minutes' in source
    assert 'focus + rest > 0' in source and 'study_history.correction' in source

def test_focus_controls():
    js=(ROOT/'app/static/js/focus_workspace.js').read_text()
    css=(ROOT/'app/static/css/focus_workspace.css').read_text()
    assert 'Escape' in js and 'aria-pressed' in js and 'toggle.hidden = false' in js
    assert 'prefers-reduced-motion' in css and '[hidden]' in css
    assert 'fetch(' not in js and 'setInterval' not in js
