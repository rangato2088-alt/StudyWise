from unittest.mock import Mock
from types import SimpleNamespace
import pytest
from app.services import recommendation_review_service as s

@pytest.fixture
def setup(monkeypatch):
    session=Mock()
    monkeypatch.setattr(s,'db',SimpleNamespace(session=session))
    monkeypatch.setattr(s,'require_access',Mock())
    monkeypatch.setattr(s,'lock_student',Mock())
    monkeypatch.setattr(s,'owned',Mock(return_value={'recommendation_type':'DURATION','recommendation_state':'PENDING'}))
    q=Mock();q.return_value.rowcount=1;q.return_value.mappings.return_value.all.return_value=[{'task_id':5,'suggested_remaining_focus_minutes':90}]
    monkeypatch.setattr(s,'execute',q)
    return session

def test_review(setup):
    assert s.review_recommendation(1,2)['details'][0][0]['task_id']==5
    setup.rollback.assert_called_once()
    setup.commit.assert_not_called()

def test_foreign_review(setup):
    s.owned.return_value=None
    assert s.review_recommendation(1,2) is None
    s.execute.assert_not_called()

def test_denied_review(setup):
    s.require_access.side_effect=PermissionError()
    with pytest.raises(PermissionError): s.review_recommendation(1,2)
    s.owned.assert_not_called()

def test_dismiss(setup):
    assert s.dismiss_recommendation(1,2)
    s.owned.assert_called_once_with(1,2,locked=True)
    setup.commit.assert_called_once()

def test_duplicate_dismiss(setup):
    s.owned.return_value={'recommendation_state':'DISMISSED'}
    assert not s.dismiss_recommendation(1,2)
    s.execute.assert_not_called()
    setup.commit.assert_not_called()

def test_applied_protected(setup):
    s.owned.return_value={'recommendation_state':'APPLIED'}
    with pytest.raises(ValueError): s.dismiss_recommendation(1,2)
    s.execute.assert_not_called()

def test_foreign_dismiss(setup):
    s.owned.return_value=None
    with pytest.raises(LookupError): s.dismiss_recommendation(1,2)
    s.execute.assert_not_called()

def test_revoked_during_dismiss(setup):
    s.require_access.side_effect=[None,PermissionError()]
    with pytest.raises(PermissionError): s.dismiss_recommendation(1,2)
    setup.rollback.assert_called_once()
    setup.commit.assert_not_called()
