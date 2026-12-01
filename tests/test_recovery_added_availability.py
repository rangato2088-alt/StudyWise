from datetime import timedelta
from test_continuous_scheduling_engine import make_corrected_engine, NOW
from app.algorithms.recovery_capacity_reconciler import RecoveryCapacityReconciler as R
from app.algorithms.recovery_free_capacity import RecoveryInterval
from app.algorithms.repeated_recovery_engine import RepeatedRecoveryEngine


def iv(a,b):
    return RecoveryInterval(NOW+timedelta(minutes=a), NOW+timedelta(minutes=b))


def test_new_availability_allocated_and_used_before_reserve():
    engine=make_corrected_engine([{'id':1,'minutes':180}], windows=[(0,120),(2880,3120)], allocation=80)
    cap=R.reconcile([iv(0,96)],[iv(96,120)],[iv(0,120),iv(2880,3120)],NOW,allocation_percent=80)
    assert (cap.normal_minutes,cap.reserve_minutes,cap.new_availability_minutes)==(288,72,240)
    provider=R.build_provider(engine.provider,cap)
    result=RepeatedRecoveryEngine(engine.foundation,provider,()).generate()
    assert result.unallocated_focus_minutes==0
    assert result.additional_reserve_minutes==0
    assert any(b.kind=='STUDY' and b.start>=iv(2880,3120).start for b in result.schedule.blocks)


def test_repeated_recovery_preserves_new_segment_boundaries():
    cap=R.reconcile([iv(0,96),iv(120,160)],[iv(96,120)],[iv(0,180)],NOW,allocation_percent=80)
    assert cap.normal_windows==(iv(0,96),iv(120,160),iv(160,176))
    assert cap.reserve_windows==(iv(96,120),iv(176,180))
    again=R.reconcile(cap.normal_windows,cap.reserve_windows,[iv(0,180)],NOW,allocation_percent=80)
    assert again.new_availability_minutes==0
    assert again.normal_windows==cap.normal_windows
    assert again.reserve_windows==cap.reserve_windows


def test_elapsed_new_availability_is_not_recreated():
    cap=R.reconcile([iv(0,96)],[iv(96,120)],[iv(0,120),iv(180,240)],
                    NOW+timedelta(minutes=200,seconds=1),allocation_percent=80)
    assert cap.new_availability_minutes==39
    assert (cap.normal_minutes,cap.reserve_minutes)==(31,8)
    assert cap.normal_windows[0].start==iv(201,240).start


def test_new_capacity_staging_preserves_existing_segments(monkeypatch):
    from app.services import capacity_accounting_service as service
    cap=R.reconcile([iv(0,96)],[iv(96,120)],[iv(0,120),iv(2880,3120)],NOW,allocation_percent=80)
    old=[{'start_at_utc':iv(0,120).start,'end_at_utc':iv(0,120).end}]
    calls=[]
    monkeypatch.setattr(service,'get_active_capacity_segments',lambda u,p:old)
    monkeypatch.setattr(service,'execute',lambda sql,params:calls.append((sql,params)))
    assert service.stage_new_recovery_capacity(1,2,cap)==2
    assert [(p['start'],p['end'],p['kind']) for _,p in calls]==[
        (iv(2880,3072).start,iv(2880,3072).end,'NORMAL'),
        (iv(3072,3120).start,iv(3072,3120).end,'RESERVE')]
    assert all('INSERT INTO capacity_segments' in sql for sql,_ in calls)
    assert len(old)==1
