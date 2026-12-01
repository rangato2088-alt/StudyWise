"""Read-only comparison template checks; no DB or scheduling changes."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from jinja2 import Environment, FileSystemLoader, select_autoescape
import pytest

ROOT = Path(__file__).resolve().parents[2]


def block(task, title, date, start, end, minutes, kind='STUDY', locked=False):
    return dict(block_kind=kind, task_id=task, title=title, local_date=date,
                date_label=datetime.fromisoformat(date).strftime('%A, %d %B %Y'),
                start_label=datetime.fromisoformat(f'{date}T{start}').strftime('%I:%M %p'),
                end_label=datetime.fromisoformat(f'{date}T{end}').strftime('%I:%M %p'),
                start_at_utc=datetime.fromisoformat(f'{date}T{start}'),
                end_at_utc=datetime.fromisoformat(f'{date}T{end}'), duration_minutes=minutes,
                original_capacity_kind='NORMAL', is_locked=locked)


def context():
    d='2026-12-01'; e='2026-12-02'; f='2026-12-03'
    shared=block(1,'Data Science Exam',d,'08:00','08:35',35,locked=True)
    moved=block(2,'PDSA Coursework / AVL Tree',d,'09:00','09:35',35)
    shifted=block(2,moved['title'],e,'18:00','18:35',35)
    removed=block(3,'Software Engineering Viva',e,'09:00','09:35',35)
    added=block(4,'Programming Fundamentals',f,'19:00','19:25',25)
    rest=block(None,'Suggested break',d,'08:35','08:45',10,'BREAK')
    old=[shared,rest,moved,removed]; new=[shared,rest,shifted,added]
    bm=dict(total_available_minutes=240,total_remaining_focus_minutes=105,scheduled_focus_minutes=105,unscheduled_focus_minutes=0,projected_reserve_remaining_minutes=60)
    am=dict(bm, total_available_minutes=210,scheduled_focus_minutes=95,unscheduled_focus_minutes=10,projected_reserve_remaining_minutes=40)
    def risk(title,state,unallocated):
        return dict(title=title,state=state,unallocated_minutes=unallocated,reason='Example risk evaluation',recommended_action='Review availability.')
    before=risk(removed['title'],'ON_TRACK',0); after=risk(removed['title'],'AT_RISK',10)
    ok=risk(shared['title'],'ON_TRACK',0)
    c=dict(baseline=dict(metrics=bm,risk_counts={'ON_TRACK':2}),simulated=dict(metrics=am,risk_counts={'AT_RISK':1,'ON_TRACK':1}),risk_changes=[dict(before=before,after=after,unallocated_delta=10),dict(before=ok,after=ok,unallocated_delta=0)],calendar_change_counts={'KEEP':2,'ADD':2,'REMOVE':2},period_id=1,base_version_id=1)
    return dict(c=c, result=dict(proposal_id=1,scenario_id=1,proposal_status='READY',scenario_status='PREVIEWED',is_stale=False),approved=old,simulated=new,baseline=old,placements=dict(moves=[dict(before=moved,after=shifted)],added=[added],removed=[removed]),recommendation_mode=False)


def render(ctx, workspace=False):
    env=Environment(loader=FileSystemLoader(ROOT/'app/templates'),autoescape=select_autoescape())
    env.globals.update(url_for=lambda endpoint,**kw:'/static/'+kw['filename'] if endpoint=='static' else '/'+endpoint,
        csrf_token=lambda:'test-csrf',get_flashed_messages=lambda **kw:[],
        request=SimpleNamespace(blueprint='what_if',endpoint='what_if.preview',script_root=''),
        g=SimpleNamespace(current_user=SimpleNamespace(display_name='Demo Student') if workspace else None))
    return env.get_template('what_if/preview.html').render(**ctx)


def test_comparison_three_views_and_exclusive_counts():
    html=render(context())
    assert all(f'data-wic-mode="{mode}"' in html for mode in ('split','changes','days'))
    assert html.count('data-wic-block data-side=')==8
    assert html.count('data-wic-day=')==3
    assert 'data-from=' in html and 'data-to=' in html
    assert 'Matched moves (1)' in html
    assert 'No changes will be applied from this page.' in html
    assert 'calendar-start-form' not in html and 'calendar-lock-form' not in html
    assert 'data-testid="what-if-apply"' not in html


def test_actual_risk_labels_and_locked_state():
    html=render(context())
    assert 'data-after="AT_RISK" data-impacted="yes"' in html
    assert 'data-after="ON_TRACK" data-impacted="no"' in html
    assert 'data-testid="locked-status"' in html
    assert 'Unscheduled before' in html


def test_empty_saved_calendars():
    ctx=context(); ctx.update(approved=[],simulated=[],baseline=[],placements=dict(moves=[],added=[],removed=[]))
    ctx['c']['calendar_change_counts']={'KEEP':0,'ADD':0,'REMOVE':0}
    html=render(ctx)
    assert 'No future calendar blocks' in html
    assert 'data-wic-block data-side=' not in html


def test_task_title_is_escaped():
    ctx=context();ctx['approved'][0]['title']='<img src=x onerror=alert(1)>'
    html=render(ctx)
    assert '<img src=x onerror=alert(1)>' not in html
    assert '&lt;img src=x onerror=alert(1)&gt;' in html


def test_recommendation_approval_stays_separate():
    ctx=context();ctx.update(recommendation_mode=True,can_recommendation_approve=True)
    html=render(ctx)
    assert 'data-testid="recommendation-approve"' in html
    assert 'data-wic-root' not in html
    assert 'what_if_comparison_v6.js' not in html


def test_stale_notice_is_preserved():
    ctx=context();ctx['result'].update(is_stale=True,stale_reasons=['NOT_CURRENT_PREVIEW'])
    assert 'data-testid="what-if-stale"' in render(ctx)
