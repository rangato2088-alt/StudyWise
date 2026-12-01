from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from app.services import recommendation_batch_service as s
from app.services import what_if_snapshot_service as snap

@pytest.fixture
def setup(monkeypatch):
    session=Mock()
    monkeypatch.setattr(s,'db',SimpleNamespace(session=session))
    monkeypatch.setattr(s,'lock_student',Mock())
    monkeypatch.setattr(s,'check_recommendation_access',Mock(return_value={'allowed':True}))
    monkeypatch.setattr(snap,'load_locked_snapshot',Mock(return_value=SimpleNamespace(user_id=7)))
    monkeypatch.setattr(s,'pending_ids',Mock(return_value=()))
    monkeypatch.setattr(s,'stage_duration_recommendations',Mock(return_value=(1,)))
    monkeypatch.setattr(s,'stage_multi_recommendations',Mock(return_value=(2,3)))
    monkeypatch.setattr(s,'stage_smaller_step_recommendations',Mock(return_value=(4,)))
    return session

def test_batch(setup):
    assert s.generate_recommendation_batch(7,4)==(1,2,3,4)
    s.stage_smaller_step_recommendations.assert_called_once_with(7)
    setup.commit.assert_called_once()

def test_duplicate(setup):
    s.pending_ids.return_value=(9,)
    assert s.generate_recommendation_batch(7,4)==(9,)
    s.stage_duration_recommendations.assert_not_called()
    setup.commit.assert_not_called()

def test_rollback(setup):
    s.stage_multi_recommendations.side_effect=ValueError('failure')
    with pytest.raises(ValueError): s.generate_recommendation_batch(7,4)
    setup.rollback.assert_called_once()
    setup.commit.assert_not_called()

def test_denied(setup):
    s.check_recommendation_access.return_value={'allowed':False,'decision_code':'NO_ENTITLEMENT'}
    with pytest.raises(PermissionError): s.generate_recommendation_batch(7,4)
    s.stage_duration_recommendations.assert_not_called()
    setup.commit.assert_not_called()

def test_foreign(setup):
    snap.load_locked_snapshot.return_value=SimpleNamespace(user_id=8)
    with pytest.raises(ValueError): s.generate_recommendation_batch(7,4)
    s.pending_ids.assert_not_called()

def test_recheck(setup):
    s.check_recommendation_access.side_effect=[{'allowed':True},{'allowed':False,'decision_code':'NO_CONSENT'}]
    with pytest.raises(PermissionError): s.generate_recommendation_batch(7,4)
    setup.rollback.assert_called_once()
    setup.commit.assert_not_called()

def test_retrieval(setup,monkeypatch):
    query=Mock(); query.return_value.mappings.return_value.all.return_value=[{'recommendation_id':2}]
    monkeypatch.setattr(s,'execute',query)
    assert s.list_owned_recommendations(7)==({'recommendation_id':2},)
    assert 'e.user_id=:uid' in query.call_args.args[0]
    assert query.call_args.args[1]=={'uid':7}
    setup.rollback.assert_called_once()

def test_retrieval_denied(setup,monkeypatch):
    query=Mock(); monkeypatch.setattr(s,'execute',query)
    s.check_recommendation_access.return_value={'allowed':False,'decision_code':'NO_CONSENT'}
    with pytest.raises(PermissionError): s.list_owned_recommendations(7)
    query.assert_not_called()
