from dataclasses import dataclass
import pytest
from app.services import recommendation_percentage_service as s

@dataclass(frozen=True)
class Snapshot:
    user_id: int = 7
    period_id: int = 2
    input_revision: int = 4
    period: object = None
    adjustments: object = None

@pytest.fixture
def inputs(monkeypatch):
    snap = Snapshot(period={'allocation_percent': 90}, adjustments={'workload': (1,)})
    history = {'user_id': 7, 'completed_periods': [{'period_id': 1}]}
    monkeypatch.setattr(s, 'evaluate_history_readiness', lambda h: {'types': {'PERCENTAGE': {'type_ready': True}}})
    calls = []
    def projection(x):
        p = x.adjustments['allocation'][0]['proposed_allocation_percent']; calls.append(p)
        assert not x.adjustments['workload']
        return result(p)
    monkeypatch.setattr(s, 'project', projection)
    return history, snap, calls

def result(p, unplaced=0, state='ON_TRACK', task_unplaced=None):
    return {'metrics': {'unscheduled_focus_minutes': unplaced, 'projected_reserve_booked_minutes': 0,
        'projected_reserve_remaining_minutes': 100-p, 'total_available_minutes': 100,
        'normal_minutes': p, 'reserve_minutes': 100-p},
        'risks': {1: {'state': state, 'unallocated_minutes': unplaced if task_unplaced is None else task_unplaced}}}

def test_all_options_and_no_mutation(inputs):
    h,x,c=inputs; r=s.analyze_percentage(h,x)
    assert c==[70,80,90,100] and r['recommended_percent']==70
    assert x.adjustments=={'workload':(1,)} and r['period_evidence_ids']==(1,)

def test_owner(inputs):
    h,x,c=inputs; h['user_id']=8
    with pytest.raises(ValueError, match='owner'): s.analyze_percentage(h,x)
    assert not c

def test_readiness(inputs,monkeypatch):
    h,x,c=inputs
    monkeypatch.setattr(s,'evaluate_history_readiness',lambda h:{'types':{'PERCENTAGE':{'type_ready':False}}})
    assert s.analyze_percentage(h,x) is None and not c

def test_workload_protection(inputs,monkeypatch):
    h,x,c=inputs
    monkeypatch.setattr(s,'project',lambda x: result(p:=x.adjustments['allocation'][0]['proposed_allocation_percent'],unplaced=10 if p==70 else 0))
    assert s.analyze_percentage(h,x)['recommended_percent']==80

def test_risk_protection(inputs,monkeypatch):
    h,x,c=inputs
    monkeypatch.setattr(s,'project',lambda x: result(p:=x.adjustments['allocation'][0]['proposed_allocation_percent'],state='AT_RISK' if p==70 else 'ON_TRACK'))
    assert s.analyze_percentage(h,x)['recommended_percent']==80

def test_per_task_protection(inputs,monkeypatch):
    h,x,c=inputs
    monkeypatch.setattr(s,'project',lambda x: result(p:=x.adjustments['allocation'][0]['proposed_allocation_percent'],task_unplaced=10 if p==70 else 0))
    assert s.analyze_percentage(h,x)['recommended_percent']==80

def test_infeasible_option(inputs,monkeypatch):
    h,x,c=inputs
    def project(x):
        p=x.adjustments['allocation'][0]['proposed_allocation_percent']
        if p==70: raise ValueError('Lock conflict')
        return result(p)
    monkeypatch.setattr(s,'project',project)
    r=s.analyze_percentage(h,x); assert not r['options'][70]['valid'] and r['recommended_percent']==80

def test_no_tasks(inputs,monkeypatch):
    h,x,c=inputs
    monkeypatch.setattr(s,'project',lambda x:dict(result(90),risks={}))
    assert s.analyze_percentage(h,x)['recommended_percent'] is None
