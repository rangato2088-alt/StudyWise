from pathlib import Path
from jinja2 import Environment, DictLoader, FileSystemLoader, ChoiceLoader, select_autoescape
import pytest

@pytest.fixture
def env():
    e=Environment(loader=ChoiceLoader([DictLoader({'base.html':'{% block title %}{% endblock %}{% block content %}{% endblock %}'}),FileSystemLoader(str(Path(__file__).resolve().parents[2]/'app/templates'))]),autoescape=select_autoescape(['html']))
    e.globals.update(csrf_token=lambda:'test-token',url_for=lambda endpoint,**kw:'/'+endpoint+'/'+str(kw.get('recommendation_id','')))
    return e

@pytest.mark.parametrize('kind',['WORK_TIME','DURATION','PERCENTAGE','EARLIER_START','SMALLER_STEPS'])
def test_preview_available(env,kind):
    r=dict(recommendation_type=kind,recommendation_state='PENDING',recommendation_id=2,reason='Reason',limitation='Limit')
    html=env.get_template('recommendations/detail.html').render(result=dict(recommendation=r,details=()))
    assert '/recommendations.preview_duration/2' in html and '/recommendations.dismiss/2' in html
    assert html.count('value="test-token"')==2

@pytest.mark.parametrize('state',['APPLIED','DISMISSED'])
def test_terminal(env,state):
    html=env.get_template('recommendations/detail.html').render(result=dict(recommendation=dict(recommendation_type='DURATION',recommendation_state=state),details=()))
    assert 'name="csrf_token"' not in html

def test_locked(env):
    html=env.get_template('recommendations/index.html').render(decision=dict(allowed=False,decision_code='NO_ENTITLEMENT'),rows=[dict(reason='PRIVATE')],scenarios=[dict(title='PRIVATE')])
    assert 'PRIVATE' not in html and 'name="csrf_token"' not in html and 'verified paid entitlement' in html

def test_consent(env):
    html=env.get_template('recommendations/index.html').render(decision=dict(allowed=False,decision_code='NO_CONSENT'))
    assert 'Personalisation consent is required' in html

def test_generate_escape(env):
    html=env.get_template('recommendations/index.html').render(decision=dict(allowed=True),rows=[],scenarios=[dict(scenario_id=1,title='<script>bad</script>')])
    assert 'name="scenario_id"' in html and 'value="test-token"' in html and '&lt;script&gt;' in html and '<script>bad' not in html
