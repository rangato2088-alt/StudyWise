from datetime import datetime, timedelta
from unittest.mock import Mock
import pytest
from app.services import task_postponement_service as service


@pytest.fixture
def setup(monkeypatch):
    now = datetime(2026, 11, 27)
    row = dict(task_owner=1, block_kind='STUDY', superseded_at_utc=None,
               start_at_utc=now+timedelta(days=1), deleted_at_utc=None,
               progress_state='NOT_STARTED', remaining_focus_minutes=90, has_activity=0)
    owner=Mock(); owner.mappings.return_value.one_or_none.return_value={'period_id':2}
    block=Mock(); block.mappings.return_value.one_or_none.side_effect=lambda:row
    existing=Mock(); existing.scalar_one_or_none.return_value=None
    inserted=Mock(); inserted.lastrowid=42
    query=Mock(side_effect=[owner,block,existing,inserted])
    monkeypatch.setattr(service,'execute',query)
    monkeypatch.setattr(service,'lock_student',Mock())
    monkeypatch.setattr(service,'lock_schedule_period',Mock(return_value={'period_status':'ACTIVE'}))
    monkeypatch.setattr(service,'get_locked_blocks',Mock(return_value=[]))
    monkeypatch.setattr(service,'utc_now',lambda:now)
    return row,owner,existing,query


def test_stage(setup):
    _,_,_,query=setup
    assert service.stage_explicit_postponement(1,3,confirmed=True)==42
    assert 'INSERT INTO task_postponement_events' in query.call_args.args[0]


def test_confirmation(setup):
    with pytest.raises(ValueError): service.stage_explicit_postponement(1,3)
    setup[3].assert_not_called()


def test_foreign(setup):
    setup[1].mappings.return_value.one_or_none.return_value=None
    with pytest.raises(ValueError): service.stage_explicit_postponement(1,3,confirmed=True)
    assert setup[3].call_count==1


def test_duplicate(setup):
    setup[2].scalar_one_or_none.return_value=42
    assert service.stage_explicit_postponement(1,3,confirmed=True)==42
    assert setup[3].call_count==3


@pytest.mark.parametrize('field,value',[('has_activity',1),('progress_state','COMPLETED'),('superseded_at_utc',datetime(2026,11,26)),('start_at_utc',datetime(2026,11,26))])
def test_ineligible(setup,field,value):
    setup[0][field]=value
    with pytest.raises(ValueError): service.stage_explicit_postponement(1,3,confirmed=True)
    assert setup[3].call_count==2


def test_locked(setup):
    service.get_locked_blocks.return_value=[{'approved_block_id':3}]
    with pytest.raises(ValueError): service.stage_explicit_postponement(1,3,confirmed=True)
    assert setup[3].call_count==2


def test_collect(setup):
    query=setup[3]; query.side_effect=None
    query.return_value.mappings.return_value.all.return_value=[{'event_id':42,'user_id':1}]
    assert service.collect_postponement_evidence(1)==({'event_id':42,'user_id':1},)
    sql,args=query.call_args.args
    assert 'pp.user_id=:user_id' in sql and 'mt.user_id=:user_id' in sql
    assert 'av.superseded_at_utc IS NOT NULL' in sql and args['user_id']==1
