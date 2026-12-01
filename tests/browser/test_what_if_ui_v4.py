"""Presentation regression tests, no database required."""
from pathlib import Path
from runpy import run_path
from datetime import datetime
from types import SimpleNamespace
import pytest
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parents[2]
explain = run_path(str(ROOT/'app/services/what_if_ui_service.py'))['explain_placements']

def block(start, end, task=1, kind='STUDY'):
    return dict(kind=kind, task_id=task, start_at_utc=f'2026-11-30T{start}:00', end_at_utc=f'2026-11-30T{end}:00')

def changes(old,new):
    return dict(calendar_changes=[dict(kind='REMOVE',before=x) for x in old]+[dict(kind='ADD',after=x) for x in new])

def test_unique_moved_equivalent():
    x=explain(changes([block('08:00','08:30')],[block('09:00','09:30')]))
    assert len(x['moves']) == 1 and not x['removed'] and not x['added']

@pytest.mark.parametrize('old,new', [
    ([block('08:00','08:30'),block('09:00','09:30')],[block('10:00','10:30')]),
    ([block('08:00','08:30')],[block('08:00','08:30')]),
    ([block('08:00','08:30')],[block('09:00','09:45')]),
    ([block('08:00','08:30')],[block('09:00','09:30',task=2)]),
    ([block('08:00','08:30',kind='BREAK')],[block('09:00','09:30',kind='BREAK')]),
])
def test_no_invented_moves(old,new):
    x=explain(changes(old,new))
    assert not x['moves'] and x['removed']==old and x['added']==new

@pytest.fixture
def render():
    env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=select_autoescape())
    env.globals.update(url_for=lambda endpoint,**kw:'/static/'+kw['filename'] if endpoint=='static' else '/'+endpoint,
        csrf_token=lambda:'test-csrf',get_flashed_messages=lambda **kw:[],
        request=SimpleNamespace(blueprint='what_if',endpoint='what_if.detail',script_root=''),g=SimpleNamespace(current_user=None))
    return lambda name,**ctx:env.get_template('what_if/'+name+'.html').render(**ctx)

def detail_context(status='DRAFT',period='ACTIVE'):
    return dict(scenario=dict(title='Test <scenario>',scenario_status=status,period_status=period,period_id=1),
        adjustments={k:[] for k in ['allocation','availability','workload','hypothetical_tasks','missed_blocks']},
        tasks=[dict(task_id=1,title='Study',subtask_title=None,remaining_focus_minutes=90)],
        blocks=[dict(approved_block_id=10,title='Locked item',date_label='Monday',start_label='08:30',duration_minutes=30,is_locked=True),
                dict(approved_block_id=11,title='Open item',date_label='Monday',start_label='09:00',duration_minutes=30,is_locked=False)],
        previews=[],subjects=[],task_types=[dict(task_type_id=1,task_type_name='Assignment')],zone='Asia/Colombo')

def test_editable_forms_and_lock_filter(render):
    html=render('detail',**detail_context())
    assert 'Test &lt;scenario&gt;' in html
    for marker in ['scenario-allocation','scenario-availability','scenario-workload','scenario-hypothetical','scenario-missed','scenario-generate','scenario-discard']:
        assert f'data-testid="{marker}"' in html
    assert 'Locked item' not in html and 'Open item' in html
    assert html.count('data-sw-duration required')==2
    assert 'name="csrf_token" value="test-csrf"' in html

@pytest.mark.parametrize('status,period',[('DISCARDED','ACTIVE'),('APPLIED','ACTIVE'),('DRAFT','CLOSED')])
def test_read_only_scenario(render,status,period):
    html=render('detail',**detail_context(status,period))
    assert 'data-testid="scenario-generate"' not in html
    assert 'data-testid="scenario-discard"' not in html
    assert 'data-testid="scenario-workload"' not in html

@pytest.mark.parametrize('stale,applied',[(False,False),(True,False),(True,True)])
def test_simulation_is_always_read_only(render,stale,applied):
    row=dict(title='Exam',state='AT_RISK',reason='Limited capacity',recommended_action='Review availability')
    metrics=dict(scheduled_focus_minutes=90)
    c=dict(baseline=dict(metrics=metrics,risks={'1':row}),simulated=dict(metrics=metrics,risks={'1':row},risk_counts={'AT_RISK':1}),metric_deltas={'scheduled_focus_minutes':0},risk_changes=[dict(before=row,after=row)],calendar_change_counts={'ADD':1,'REMOVE':1,'KEEP':0})
    html=render('preview',result=dict(proposal_status='APPROVED' if applied else 'READY',scenario_status='APPLIED' if applied else 'PREVIEWED',proposal_id=1,scenario_id=1,is_stale=stale,stale_reasons=['NOT_CURRENT_PREVIEW'],summary={'applied_version_id':2}),c=c,can_apply=not stale,needs_availability=True,can_postpone=True,approved=[],simulated=[],baseline=[],placements=explain(changes([block('08:00','08:30')],[block('09:00','09:30')])))
    assert 'Matched moves (1)' in html and 'Exam' in html
    assert 'data-testid="what-if-apply"' not in html
    assert 'data-testid="recommendation-approve"' not in html
    assert ('data-testid="what-if-read-only"' in html)==(not applied)
    assert ('data-testid="what-if-stale"' in html)==(stale and not applied)
    assert 'name="availability_confirmed"' not in html and 'name="postponement_confirmed"' not in html


def test_recommendation_review_has_separate_approval(render):
    metrics=dict(scheduled_focus_minutes=90)
    c=dict(baseline=dict(metrics=metrics),simulated=dict(metrics=metrics),risk_changes=[])
    result=dict(proposal_status='READY',scenario_status='PREVIEWED',proposal_id=1,scenario_id=1,is_stale=False)
    html=render('preview',result=result,c=c,recommendation_mode=True,can_recommendation_approve=True,approved=[],simulated=[],baseline=[])
    assert 'data-testid="recommendation-approve"' in html
    assert 'action="/recommendations.approve_preview"' in html
    assert 'data-testid="what-if-apply"' not in html
