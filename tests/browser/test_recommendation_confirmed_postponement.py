from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
import json
import pytest
from app.services import confirmed_postponement_service as s
from app.services import recommendation_smaller_persistence_service as p
from test_recommendation_smaller_steps import setup as evidence_setup

NOW=datetime(2026,11,27,8)

def row(start, minutes=30, **extra):
    return dict(dict(block_kind='STUDY',task_id=2,start_at_utc=NOW+timedelta(minutes=start),end_at_utc=NOW+timedelta(minutes=start+minutes)),**extra)

def test_exact_move():
    old=row(60); other=row(180); new=row(240)
    assert s.prove_later_move(old,[old,other],[other,new])==s.time_key(new)

@pytest.mark.parametrize('after', [[],[row(60)],[row(30)],[row(120,25)],[row(120),row(180)],[row(120,task_id=99)]])
def test_invalid_move(after):
    old=row(60)
    with pytest.raises(ValueError): s.prove_later_move(old,[old],after)

@pytest.fixture
def staged(monkeypatch):
    old=row(60,approved_block_id=12,version_id=3,is_locked=False,has_activity=False)
    new=row(120,approved_block_id=25,version_id=4)
    adjustments=dict(allocation=(),availability=(),workload=(),hypothetical_tasks=(),missed_blocks=({'approved_block_id':12},))
    snap=SimpleNamespace(user_id=7,period_id=5,active_version={'version_id':3},base_version_id=3,captured_at_utc=NOW,approved_blocks=(old,),adjustments=adjustments)
    preview={'comparison':{'simulated':{'sessions':[dict(new,kind='STUDY')]}}}
    monkeypatch.setattr(s,'lock_application_inputs',Mock(return_value=(snap,preview)))
    monkeypatch.setattr(s,'stage_explicit_postponement',Mock(return_value=9))
    monkeypatch.setattr(s,'stage_scenario_approval',Mock(return_value=4))
    records=Mock(); records.mappings.return_value.all.return_value=[new]
    summary=Mock(); summary.scalar_one.return_value=json.dumps({'applied_version_id':4})
    query=Mock(side_effect=[records,summary,Mock()]); monkeypatch.setattr(s,'execute',query)
    return snap,records,query

def test_approval_proof(staged):
    assert s.stage_confirmed_postponement(7,6,confirmed=True,availability_confirmed=True,postponement_confirmed=True)==4
    s.stage_explicit_postponement.assert_called_once_with(7,12,confirmed=True)
    s.stage_scenario_approval.assert_called_once_with(7,6,confirmed=True,availability_confirmed=True)
    proof=json.loads(staged[2].call_args.args[1]['summary'])['explicit_postponement']
    assert proof==dict(event_id=9,original_block_id=12,replacement_block_id=25)

def test_consent(staged):
    with pytest.raises(ValueError): s.stage_confirmed_postponement(7,6,confirmed=True,availability_confirmed=True)
    s.lock_application_inputs.assert_not_called()

def test_mixed_scenario(staged):
    staged[0].adjustments['workload']=({'task_id':2},)
    with pytest.raises(ValueError): s.stage_confirmed_postponement(7,6,confirmed=True,availability_confirmed=True,postponement_confirmed=True)
    s.stage_explicit_postponement.assert_not_called()

def test_actual_move_mismatch(staged):
    staged[1].mappings.return_value.all.return_value=[row(180,approved_block_id=25)]
    with pytest.raises(ValueError): s.stage_confirmed_postponement(7,6,confirmed=True,availability_confirmed=True,postponement_confirmed=True)
    assert staged[2].call_count==1  # caller must roll back staged approval and event

def test_collect_requires_saved_proof(monkeypatch):
    record=dict(event_id=9,user_id=7,task_id=2,postponed_at_utc=NOW,original_block_id=12,replacement_block_id=25,replacement_version_id=4)
    q=Mock(); q.mappings.return_value.all.return_value=[dict(record,summary='{}'),dict(record,summary=json.dumps({'applied_version_id':4,'explicit_postponement':{'event_id':9,'original_block_id':12,'replacement_block_id':25}}))]
    query=Mock(return_value=q); monkeypatch.setattr(s,'execute',query)
    assert s.collect_verified_postponements(7,NOW)==(dict(event_id=9,user_id=7,task_id=2,postponed_at_utc=NOW,event_kind='EXPLICIT_POSTPONEMENT'),)
    assert 'mt.user_id=:uid' in query.call_args.args[0]
    q.mappings.return_value.all.return_value=[dict(record,summary='{}')]
    assert s.collect_verified_postponements(7,NOW)==()

@pytest.fixture
def evidence(monkeypatch):
    history,task,events=evidence_setup()
    history['timezone_name']='UTC'
    # MySQL's BOOLEAN representation may be int rather than Python bool.
    task['splitting_allowed']=1
    monkeypatch.setattr(p,'collect_verified_postponements',Mock(return_value=tuple(events)))
    monkeypatch.setattr(p,'lock_student',Mock())
    monkeypatch.setattr(p,'collect_authorized_history',Mock(return_value={'history':history,'access':dict(allowed=True,consent_id=1,entitlement_id=2)}))
    calls=[]
    def execute(sql,params):
        calls.append((sql,params));return SimpleNamespace(lastrowid=len(calls))
    monkeypatch.setattr(p,'execute',execute)
    return history,task,events,calls

def test_readiness_real_evidence(evidence):
    h,_,e,_=evidence
    ready,candidates,_=p.evaluate_smaller_evidence(h)
    assert ready['types']['SMALLER_STEPS']['type_ready'] and len(candidates)==1
    p.collect_verified_postponements.return_value=tuple(e[:2])
    ready,candidates,_=p.evaluate_smaller_evidence(h)
    assert ready['types']['SMALLER_STEPS']['relevant_example_count']==2 and not candidates

def test_persist_steps(evidence):
    h,t,e,calls=evidence
    ids=p.stage_smaller_step_recommendations(h['user_id'])
    assert len(ids)==1
    assert sum('INSERT INTO recommendation_postponement_evidence' in q for q,_ in calls)==3
    assert sum('INSERT INTO recommendation_smaller_step_items' in q for q,_ in calls)==4
    assert sum(x['suggested_focus_minutes'] for q,x in calls if 'INSERT INTO recommendation_smaller_step_items' in q)==t['remaining_focus_minutes']

def test_no_evidence_no_writes(evidence):
    p.collect_verified_postponements.return_value=()
    assert p.stage_smaller_step_recommendations(evidence[0]['user_id'])==() and not evidence[3]

def test_access_denied_no_writes(evidence):
    p.collect_authorized_history.return_value['access']['allowed']=False
    with pytest.raises(PermissionError): p.stage_smaller_step_recommendations(evidence[0]['user_id'])
    p.collect_verified_postponements.assert_not_called()
    assert not evidence[3]
