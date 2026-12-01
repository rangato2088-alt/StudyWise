from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace
import pytest
from app.services.what_if_snapshot_service import ScenarioSnapshot
from app.services import recommendation_split_application_service as svc

NOW=datetime(2027,1,1)
ITEMS=tuple(dict(step_order=i,suggested_step_title=f'Work segment {i}',suggested_focus_minutes=30) for i in (1,2,3))

def snapshot():
    unit=dict(task_id=7,main_task_id=8,unit_kind='STANDALONE',progress_state='NOT_STARTED',completed_at_utc=None,splitting_allowed=True,remaining_focus_minutes=90,difficulty=3,created_at_utc=NOW)
    parent=dict(main_task_id=8,user_id=1,task_kind='STANDALONE',deadline_at_utc=NOW+timedelta(days=7))
    return ScenarioSnapshot(1,2,3,NOW,{'input_revision':1},{},{},{8:parent},{7:unit},(),(),{'workload':()}, {'version_id':4},(),(),0)

def test_conversion_preserves_original_and_workload():
    s=snapshot(); t,ids=svc.split_snapshot(s,7,ITEMS)
    assert ids[0]==7 and len(ids)==3 and all(i>=2**64 for i in ids[1:])
    assert sum(t.units[i]['remaining_focus_minutes'] for i in ids)==90
    assert t.parents[8]['task_kind']=='GROUP' and s.parents[8]['task_kind']=='STANDALONE'
    assert t.dependencies==tuple(zip(ids,ids[1:]))
    assert all(t.units[i]['unit_kind']=='SUBTASK' for i in ids)

def test_reject_changed_workload():
    with pytest.raises(ValueError): svc.split_snapshot(snapshot(),7,ITEMS[:2])

def test_reject_dependencies():
    with pytest.raises(ValueError): svc.split_snapshot(replace(snapshot(),dependencies=((9,7),)),7,ITEMS)

def test_reject_activity_and_lock():
    for activity,locked in [(True,False),(False,True)]:
        block=dict(task_id=7,has_activity=activity,is_locked=locked,end_at_utc=NOW+timedelta(days=1))
        with pytest.raises(ValueError): svc.split_snapshot(replace(snapshot(),approved_blocks=(block,)),7,ITEMS)

def test_reject_started_task():
    s=snapshot(); s.units[7]['progress_state']='IN_PROGRESS'
    with pytest.raises(ValueError): svc.split_snapshot(s,7,ITEMS)

def test_reject_extra_adjustments():
    with pytest.raises(ValueError): svc.split_snapshot(replace(snapshot(),adjustments={'workload':({},)}),7,ITEMS)

def test_reject_foreign_parent():
    s=snapshot(); s.parents[8]['user_id']=2
    with pytest.raises(ValueError): svc.split_snapshot(s,7,ITEMS)

def test_comparison_preserves_other_tasks():
    _,ids=svc.split_snapshot(snapshot(),7,ITEMS)
    def risk(m,unallocated=0,state='ON_TRACK'): return dict(required_minutes=m,unallocated_minutes=unallocated,state=state)
    c={'baseline':{'risks':{7:risk(90),9:risk(30)}},'simulated':{'risks':{**{i:risk(30) for i in ids},9:risk(30)}}}
    svc.validate_split_comparison(c,ids)
    c['simulated']['risks'][9]=risk(30,5,'AT_RISK')
    with pytest.raises(ValueError): svc.validate_split_comparison(c,ids)
    c['simulated']['risks'][9]=risk(30); c['simulated']['risks'][ids[-1]]=risk(30,5)
    with pytest.raises(ValueError): svc.validate_split_comparison(c,ids)

def test_stage_mapping_and_dependency_writes(monkeypatch):
    s=snapshot(); _,ids=svc.split_snapshot(s,7,ITEMS); calls=[]; new=iter([101,102])
    def execute(sql,p):
        calls.append((sql,p))
        return SimpleNamespace(rowcount=1,lastrowid=next(new) if 'INSERT INTO executable_tasks' in sql else None)
    monkeypatch.setattr(svc,'execute',execute)
    assert svc.stage_split(s,ids,ITEMS)=={ids[1]:101,ids[2]:102}
    assert [p for sql,p in calls if 'INSERT INTO task_dependencies' in sql]==[{'a':7,'b':101},{'a':101,'b':102}]
    assert sum('input_revision=input_revision+1' in sql for sql,p in calls)==1

def test_stage_stops_on_parent_conflict(monkeypatch):
    s=snapshot(); _,ids=svc.split_snapshot(s,7,ITEMS); calls=[]
    def execute(sql,p): calls.append(sql); return SimpleNamespace(rowcount=0)
    monkeypatch.setattr(svc,'execute',execute)
    with pytest.raises(ValueError): svc.stage_split(s,ids,ITEMS)
    assert len(calls)==1
