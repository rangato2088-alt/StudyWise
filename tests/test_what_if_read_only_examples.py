"""Pure scheduling checks: no database fixtures, no real academic writes."""
from dataclasses import replace
from datetime import datetime, timedelta
import pytest
from app.services.what_if_snapshot_service import ScenarioSnapshot, freeze
from app.services.what_if_engine_service import simulate_snapshot
from app.services.what_if_comparison_service import compare_snapshot


@pytest.fixture
def demo_snapshot():
    now=datetime(2026,11,30,8)
    start=now+timedelta(hours=2)
    end=start+timedelta(hours=4)
    parents={i:dict(main_task_id=i,title=title,importance=importance,deadline_at_utc=end,
        task_kind='STANDALONE',created_at_utc=now) for i,title,importance in [(1,'Database assignment',5),(2,'Java exam revision',3)]}
    units={i:dict(task_id=i,main_task_id=i,unit_kind='STANDALONE',subtask_title=None,
        remaining_focus_minutes=minutes,difficulty=3,splitting_allowed=True,
        progress_state='NOT_STARTED',created_at_utc=now) for i,minutes in [(1,100),(2,80)]}
    changes={key:[] for key in ('allocation','availability','workload','hypothetical_tasks','missed_blocks')}
    s=ScenarioSnapshot(1,1,1,now,freeze(dict(input_revision=1,allocation_percent=80)),
        freeze(dict(scenario_status='DRAFT')),freeze(dict(study_style='25_5',temporary_25_5_trial=False)),
        freeze(parents),freeze(units),(),freeze([dict(start_at_utc=start,end_at_utc=end)]),
        freeze(changes),None,(),(),0)
    original=simulate_snapshot(s,apply_adjustments=False)
    blocks=tuple(dict(approved_block_id=i+1,version_id=1,block_kind=b['kind'],task_id=b['task_id'],
        start_at_utc=b['start_at_utc'],end_at_utc=b['end_at_utc'],original_capacity_kind=b['projected_capacity_kind'],
        is_locked=False,has_activity=False) for i,b in enumerate(original['sessions']))
    return replace(s,active_version=freeze(dict(version_id=1)),approved_blocks=freeze(blocks))


@pytest.mark.parametrize('kind',['allocation','add_availability','remove_availability','workload','hypothetical','missed'])
def test_real_engine_scenario_isolation(demo_snapshot,kind):
    s=demo_snapshot
    start=s.availability[0]['start_at_utc'];end=s.availability[0]['end_at_utc']
    adjustments={k:[] for k in s.adjustments}
    if kind=='allocation': adjustments['allocation']=[dict(proposed_allocation_percent=70)]
    elif kind=='add_availability': adjustments['availability']=[dict(adjustment_kind='ADD',start_at_utc=end,end_at_utc=end+timedelta(hours=1))]
    elif kind=='remove_availability': adjustments['availability']=[dict(adjustment_kind='REMOVE',start_at_utc=end-timedelta(hours=2),end_at_utc=end)]
    elif kind=='workload': adjustments['workload']=[dict(task_id=2,proposed_remaining_focus_minutes=140)]
    elif kind=='hypothetical': adjustments['hypothetical_tasks']=[dict(hypothetical_task_id=1,scenario_id=1,title='New task',estimated_focus_minutes=30,importance=3,difficulty=3,splitting_allowed=True,subject_id=None,task_type_id=1,other_task_type_name=None,deadline_at_utc=end)]
    else:
        b=next(b for b in s.approved_blocks if b['block_kind']=='STUDY')
        adjustments['missed_blocks']=[dict(approved_block_id=b['approved_block_id'])]
    changed=replace(s,adjustments=freeze(adjustments))
    result=compare_snapshot(changed)
    before=result['baseline']['metrics'];after=result['simulated']['metrics'];delta=result['metric_deltas']
    assert before['total_remaining_focus_minutes']==180 and before['total_available_minutes']==240
    assert after['scheduled_focus_minutes']+after['unscheduled_focus_minutes']==after['total_remaining_focus_minutes']
    assert result['capacity_mode']=='PROJECTED_ONLY'
    assert s.period['allocation_percent']==80 and s.units[2]['remaining_focus_minutes']==80
    assert changed.approved_blocks==s.approved_blocks and not any(s.adjustments.values())
    if kind=='allocation': assert delta['reserve_minutes']==24 and result['input_summary']['after_allocation']==70
    elif kind=='add_availability': assert delta['total_available_minutes']==60
    elif kind=='remove_availability': assert delta['total_available_minutes']==-120 and after['unscheduled_focus_minutes']==80
    elif kind=='workload': assert delta['total_remaining_focus_minutes']==60
    elif kind=='hypothetical': assert delta['total_remaining_focus_minutes']==30 and len(s.units)==2
    else:
        assert delta['total_available_minutes']==-25
        assert all(x['end_at_utc']<=b['start_at_utc'] or x['start_at_utc']>=b['end_at_utc'] for x in result['simulated']['sessions'])


def test_locked_session_cannot_be_missed(demo_snapshot):
    s=demo_snapshot
    b=next(b for b in s.approved_blocks if b['block_kind']=='STUDY')
    locked=tuple(dict(row,is_locked=True) if row['approved_block_id']==b['approved_block_id'] else row for row in s.approved_blocks)
    changed=replace(s,approved_blocks=freeze(locked),adjustments=freeze({**s.adjustments,'missed_blocks':[dict(approved_block_id=b['approved_block_id'])]}))
    with pytest.raises(ValueError,match='lock'):
        compare_snapshot(changed)
