from datetime import datetime, timedelta
from dataclasses import replace
import pytest
from app.services.reviewed_session_service import reviewed_block_ids
from app.services.what_if_snapshot_service import freeze
from app.services.what_if_engine_service import simulate_snapshot
from app.services.what_if_comparison_service import compare_snapshot
from test_what_if_read_only_examples import demo_snapshot

NOW = datetime(2026, 11, 30, 8)


def record(**changes):
    return dict(approved_block_id=1, session_state='FINALIZED',
                verification_state='VERIFIED', opened_at_utc=NOW-timedelta(minutes=30),
                closed_at_utc=NOW-timedelta(minutes=10)) | changes


@pytest.mark.parametrize('changes', [
    {'session_state':'STARTED'}, {'session_state':'PAUSED'},
    {'session_state':'REVIEW_REQUIRED'}, {'session_state':'STOPPED'},
    {'verification_state':'UNCERTAIN'}, {'verification_state':'CONFLICTED'},
    {'verification_state':None}, {'closed_at_utc':None},
    {'closed_at_utc':NOW+timedelta(minutes=1)},
    {'opened_at_utc':NOW},
])
def test_unreviewed_activity_not_releasable(changes):
    assert not reviewed_block_ids([record(**changes)], NOW)


def test_all_linked_sessions_must_be_reviewed():
    assert reviewed_block_ids([record(), record()], NOW) == {1}
    assert reviewed_block_ids([record(), record(verification_state='UNCERTAIN'),
                               record(approved_block_id=2)], NOW) == {2}
    assert not reviewed_block_ids([], NOW)


def changed_snapshot(s, **changes):
    b = next(b for b in s.approved_blocks if b['block_kind']=='STUDY')
    blocks = freeze([dict(x, **changes) if x['approved_block_id']==b['approved_block_id']
                     else x for x in s.approved_blocks])
    return replace(s, approved_blocks=blocks), b


@pytest.mark.parametrize('remaining', [0, 40, 100])
def test_reviewed_early_work_uses_latest_remaining_workload(demo_snapshot, remaining):
    s,b = changed_snapshot(demo_snapshot, has_activity=True, activity_reviewed=True)
    tid = b['task_id']
    units = {k:dict(v) for k,v in s.units.items()}
    units[tid].update(remaining_focus_minutes=remaining,
                      progress_state='COMPLETED' if remaining==0 else 'IN_PROGRESS')
    s = replace(s, units=freeze(units))
    result = compare_snapshot(s)
    for projection in ('baseline','simulated'):
        p = result[projection]
        total = sum(v['remaining_focus_minutes'] for v in units.values())
        assert p['metrics']['total_remaining_focus_minutes'] == total
        assert p['metrics']['scheduled_focus_minutes'] + p['metrics']['unscheduled_focus_minutes'] == total
        assert sum(x['duration_minutes'] for x in p['sessions'] if x['task_id']==tid) <= remaining
    assert next(x for x in s.approved_blocks if x['approved_block_id']==b['approved_block_id']) == freeze(dict(b, has_activity=True, activity_reviewed=True))


def test_used_future_without_verified_review_rejected(demo_snapshot):
    s,_ = changed_snapshot(demo_snapshot, has_activity=True)
    with pytest.raises(ValueError, match='used future'):
        simulate_snapshot(s)


def test_used_future_lock_not_silently_released(demo_snapshot):
    s,_ = changed_snapshot(demo_snapshot, has_activity=True, activity_reviewed=True, is_locked=True)
    with pytest.raises(ValueError, match='lock'):
        simulate_snapshot(s)


def test_pending_activity_remains_blocked(demo_snapshot):
    s,_ = changed_snapshot(demo_snapshot, has_activity=True, activity_reviewed=True)
    with pytest.raises(ValueError, match='pending study activity'):
        simulate_snapshot(replace(s,pending_activity_count=1))


def test_ongoing_window_not_rebooked(demo_snapshot):
    s,b = changed_snapshot(demo_snapshot, has_activity=True, activity_reviewed=True)
    s = replace(s, captured_at_utc=b['start_at_utc']+timedelta(minutes=1))
    r = compare_snapshot(s)
    for p in ('baseline','simulated'):
        assert all(x['start_at_utc']>=b['end_at_utc'] for x in r[p]['sessions'])


def ledger_fixture(kind='NORMAL', **changes):
    from app.algorithms.scheduling_engine import ScheduledBlock
    block = ScheduledBlock(kind='STUDY',start=NOW+timedelta(hours=1),
        end=NOW+timedelta(hours=1,minutes=25),task_id=1)
    item = dict(approved_block_id=1,block=block,capacity_kind=kind,
                has_activity=True,activity_reviewed=True,is_locked=False) | changes
    row = dict(event_kind='RESERVED',capacity_segment_id=4,affected_minutes=25,
        period_id=7,initial_capacity_kind=kind,segment_start=block.start,segment_end=block.end)
    return dict(period_id=7,future=[item]),row


@pytest.mark.parametrize('kind',['NORMAL','RESERVE'])
def test_future_reservation_released_once_not_consumed(monkeypatch,kind):
    from app.services import recovery_approval_service as approval
    snapshot,row=ledger_fixture(kind)
    writes=[]
    class Result:
        def mappings(self): return self
        def all(self): return [row] + [dict(event_kind='RELEASED')] * len(writes)
    def execute(sql,params):
        if 'INSERT INTO' in sql:
            assert "'RELEASED'" in sql and "'CONSUMED'" not in sql
            writes.append(params)
            return None
        return Result()
    monkeypatch.setattr(approval,'execute',execute)
    assert approval.release_future_reservations(snapshot,NOW)==25
    assert writes[0]['minutes']==25 and writes[0]['segment_id']==4
    with pytest.raises(ValueError,match='reconciliation'):
        approval.release_future_reservations(snapshot,NOW)
    assert len(writes)==1


@pytest.mark.parametrize('changes',[{'activity_reviewed':False},{'is_locked':True}])
def test_invalid_used_booking_rejected_before_ledger_writes(monkeypatch,changes):
    from app.services import recovery_approval_service as approval
    snapshot,_=ledger_fixture(**changes)
    monkeypatch.setattr(approval,'execute',lambda *a,**k:pytest.fail('Invalid booking touched ledger'))
    with pytest.raises(ValueError): approval.release_future_reservations(snapshot,NOW)


@pytest.mark.parametrize('field,value',[('affected_minutes',24),('period_id',8),('initial_capacity_kind','RESERVE'),('segment_end',NOW)])
def test_malformed_reservation_rejected(monkeypatch,field,value):
    from app.services import recovery_approval_service as approval
    snapshot,row=ledger_fixture()
    row[field]=value
    class Result:
        def mappings(self): return self
        def all(self): return [row]
    def execute(sql,params):
        assert 'INSERT INTO' not in sql
        return Result()
    monkeypatch.setattr(approval,'execute',execute)
    with pytest.raises(ValueError,match='provenance'):
        approval.release_future_reservations(snapshot,NOW)
