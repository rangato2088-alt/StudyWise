"""Render real shared templates with Jinja; no DB writes."""
from pathlib import Path
from types import SimpleNamespace
import pytest
from jinja2 import Environment, FileSystemLoader, select_autoescape
ROOT=Path(__file__).resolve().parents[2]
@pytest.fixture
def render():
    env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=select_autoescape(['html']))
    env.globals.update(url_for=lambda endpoint,**kw: {'availability.workspace_entry':'/demo/availability/','schedules.workspace_entry':'/demo/schedules/','what_if.workspace_entry':'/demo/what-if/'}.get(endpoint, '/'+endpoint+'/'+str(kw.get('filename',''))),get_flashed_messages=lambda **kw:[],csrf_token=lambda:'test-csrf')
    def run(bp='tasks',endpoint='tasks.index',user=True):
        return env.get_template('base.html').render(g=SimpleNamespace(current_user=SimpleNamespace(user_id=1) if user else None),request=SimpleNamespace(blueprint=bp,endpoint=endpoint,script_root='/demo'))
    return run

def test_guest_has_no_sidebar(render): assert 'class="sw-shell"' not in render('auth','auth.login',False)
def test_setup_has_no_sidebar(render): assert 'class="sw-shell"' not in render('onboarding','onboarding.setup')
def test_workspace_has_navigation(render):
    html = render('dashboard', 'dashboard.index')
    assert 'class="sw-shell"' in html
    assert 'href="/demo/academic-dashboard/" aria-current="page"' in html
    assert 'href="/demo/academic-dashboard/" aria-label="StudyWise dashboard"' in html
def test_active_tasks(render): assert 'href="/demo/tasks/" aria-current="page"' in render()
def test_calendar_active(render):
    assert 'href="/demo/schedules/" aria-current="page"' in render('schedules','schedules.index')
    assert 'href="/demo/planning/" aria-current="page"' in render('planning','planning.index')
def test_availability_active(render): assert 'href="/demo/availability/" aria-current="page"' in render('availability','availability.index')
def test_simulator_active(render): assert 'href="/demo/what-if/" aria-current="page"' in render('what_if','what_if.index')
def test_mobile_disclosure(render): assert '<details class="sw-mobile-nav">' in render()
def test_logout_csrf(render): assert 'action="/demo/auth/logout"' in render() and 'value="test-csrf"' in render()
def test_accessible_skip_target(render): assert 'href="#main-content"' in render() and 'id="main-content" tabindex="-1"' in render()
def test_all_destinations(render):
    html=render()
    for path in ('academic-dashboard/','tasks/','availability/','planning/','schedules/','study-timer/','study-progress/','study-history/','what-if/','recommendations/','billing/','onboarding/'):
        assert 'href="/demo/'+path+'"' in html

def test_contextual_planning_links():
    html=(ROOT/'app/templates/planning/index.html').read_text(encoding='utf-8-sig')
    tools=(ROOT/'app/templates/shared/planning_tools.html').read_text(encoding='utf-8')
    assert 'planning_tools(period' in html and all(x in tools for x in ("'schedules.index'","'availability.index'","'what_if.index'"))

def test_sidebar_removed_entries(render):
    html=render()
    assert '/demo/subjects/' not in html and '/demo/dependencies/' not in html
    assert '/demo/planning/#sw-simulations' not in html


def test_planning_cards_use_period_context():
    env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=True)
    env.globals.update(url_for=lambda endpoint,**kw: '/'+endpoint+'/'+str(kw['period_id']))
    html=env.get_template('shared/planning_tools.html').module.planning_tools(SimpleNamespace(period_id=42))
    for endpoint in ('schedules.index','availability.index','what_if.index'):
        assert f'href="/{endpoint}/42"' in html
    assert html.count('class="sw-tool-illustration"') == 3

def test_calendar_shortcut_keeps_simulator_test_selector():
    env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=True)
    env.globals.update(url_for=lambda endpoint,**kw: '/'+endpoint+'/'+str(kw['period_id']))
    html=env.get_template('shared/planning_tools.html').module.planning_tools(SimpleNamespace(period_id=42),current='calendar',calendar_entry=True)
    assert 'data-testid="what-if-entry"' in html
    assert 'href="/schedules.index/42"' not in html


def test_sidebar_renders_without_other_blueprints():
    """A billing-only Flask app must not build unrelated blueprint endpoints."""
    env = Environment(loader=FileSystemLoader(ROOT/'app/templates'), autoescape=True)
    def billing_only_url_for(endpoint, **kwargs):
        if endpoint == 'static':
            return '/demo/static/' + kwargs['filename']
        if endpoint.startswith('billing.'):
            return '/demo/billing/'
        raise AssertionError(f'Unregistered endpoint: {endpoint}')
    env.globals.update(url_for=billing_only_url_for, get_flashed_messages=lambda **kw: [], csrf_token=lambda: 'test-csrf')
    html = env.get_template('base.html').render(
        g=SimpleNamespace(current_user=SimpleNamespace(user_id=42)),
        request=SimpleNamespace(blueprint='billing', endpoint='billing.index', script_root='/demo'),
    )
    for path in ('availability/', 'schedules/', 'what-if/'):
        assert f'href="/demo/{path}"' in html
    assert 'href="/demo/billing/" aria-current="page"' in html


def test_workspace_menu_order(render):
    import re
    html = render('dashboard', 'dashboard.index')
    groups = re.findall(r'<div class="sw-nav-group"><p>Workspace</p>(.*?)</div>', html, re.S)
    assert len(groups) == 2  # Desktop and mobile share the same menu.
    for group in groups:
        assert re.findall(r'<a href="([^"]+)"', group) == [
            '/demo/academic-dashboard/', '/demo/availability/', '/demo/tasks/', '/demo/planning/', '/demo/schedules/'
        ]
    assert '/demo/planning/' in html
    assert '/demo/auth/workspace' not in html
