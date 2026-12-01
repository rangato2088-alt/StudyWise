"""Saved simulation history is a UI-only change; no database needed."""
from pathlib import Path
from jinja2 import ChoiceLoader, DictLoader, Environment, FileSystemLoader, select_autoescape
import pytest

ROOT = Path(__file__).resolve().parents[1]


def render_history(previews, status='DRAFT'):
    env = Environment(loader=ChoiceLoader([
        DictLoader({'base.html': '{% block title %}{% endblock %}{% block content %}{% endblock %}'}),
        FileSystemLoader(ROOT / 'app/templates'),
    ]), autoescape=select_autoescape())
    env.globals.update(url_for=lambda endpoint, **kw: '/static/' + kw['filename'] if endpoint == 'static' else '/comparison/' + str(kw.get('proposal_id', '')) if endpoint == 'what_if.preview' else '/scenario', csrf_token=lambda: 'test-token')
    return env.get_template('what_if/detail.html').render(
        scenario=dict(title='Test scenario', scenario_status=status, period_status='ACTIVE', period_id=1),
        adjustments={k: [] for k in ['allocation', 'availability', 'workload', 'hypothetical_tasks', 'missed_blocks']},
        tasks=[], blocks=[], previews=previews, subjects=[], task_types=[], zone='Asia/Colombo')


@pytest.mark.parametrize('status', ['DRAFT', 'DISCARDED'])
def test_saved_modal_preserves_comparison_links(status):
    html = render_history([dict(proposal_id=14, proposal_status='READY'), dict(proposal_id=13, proposal_status='STALE')], status)
    assert '<dialog class="wi-saved-dialog"' in html
    assert 'aria-haspopup="dialog" aria-controls="wi-saved"' in html
    assert 'aria-labelledby="wi-saved-title"' in html
    assert 'data-wi-saved-close' in html
    assert 'class="wi-saved-count">2<' in html
    assert html.count('href="/comparison/14"') == 1
    assert html.count('href="/comparison/13"') == 1
    assert html.index('href="/comparison/14"') < html.index('href="/comparison/13"')
    assert 'Earlier snapshot' in html
    assert 'data-wi-saved-list' in html and 'id="wi-saved-fallback"' in html
    assert 'data-testid="what-if-apply"' not in html
    assert ('data-testid="scenario-generate"' in html) == (status == 'DRAFT')


def test_empty_saved_modal():
    html = render_history([])
    assert 'No saved simulations yet.' in html
    assert 'class="wi-saved-count">0<' in html
    assert 'href="/comparison/' not in html
