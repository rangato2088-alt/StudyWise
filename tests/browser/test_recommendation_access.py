from datetime import datetime
import pytest
from app.services import recommendation_access_service as service


class Result:
    def __init__(self, row): self.row = row
    def mappings(self): return self
    def one_or_none(self): return self.row


def setup(monkeypatch, consent=None, grant=None):
    calls=[]
    rows=iter([consent,grant])
    monkeypatch.setattr(service,'utc_now',lambda:datetime(2026,11,27,12))
    def query(sql,params):
        calls.append((sql,params))
        return Result(next(rows))
    monkeypatch.setattr(service,'execute',query)
    return calls


def test_invalid_user(monkeypatch):
    calls=setup(monkeypatch)
    with pytest.raises(ValueError): service.check_recommendation_access(True)
    assert not calls


@pytest.mark.parametrize('consent',[None,{'consent_id':1,'consent_granted':0}])
def test_consent_denial(monkeypatch,consent):
    calls=setup(monkeypatch,consent)
    assert service.check_recommendation_access(7)['decision_code']=='NO_CONSENT'
    assert len(calls)==1


def test_missing_grant_blocks_collection(monkeypatch):
    setup(monkeypatch,{'consent_id':1,'consent_granted':1})
    monkeypatch.setattr(service,'collect_verified_history',lambda uid:pytest.fail('History accessed without entitlement'))
    with pytest.raises(PermissionError,match='NO_ENTITLEMENT'):
        service.collect_authorized_history(7)


def test_authorized_collection(monkeypatch):
    setup(monkeypatch,{'consent_id':1,'consent_granted':1},{'entitlement_id':2})
    monkeypatch.setattr(service,'collect_verified_history',lambda uid:{'user_id':uid})
    result=service.collect_authorized_history(7)
    assert result['access']=={'allowed':True,'decision_code':'ALLOWED','consent_id':1,'entitlement_id':2}
    assert result['history']=={'user_id':7}


def test_query_guards(monkeypatch):
    calls=setup(monkeypatch,{'consent_id':1,'consent_granted':1})
    service.check_recommendation_access(7)
    assert all(p['uid']==7 and p['now']==datetime(2026,11,27,12) for _,p in calls)
    assert 'ORDER BY c.decided_at_utc DESC,c.consent_id DESC' in calls[0][0]
    sql=calls[1][0]
    for guard in ("e.entitlement_status='ACTIVE'", 'e.starts_at_utc<=:now',
                  'e.ends_at_utc>:now','s.user_id=:uid','c.user_id=:uid',
                  "p.payment_status='SUCCEEDED'", "bp.payment_status='SUCCEEDED'",
                  "b.period_state='PAID'",'pe.signature_verified=1',
                  "pe.processing_state='APPLIED'", "u.account_status='ACTIVE'"):
        assert guard in sql
