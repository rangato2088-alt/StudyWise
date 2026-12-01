from datetime import datetime, date
import pytest
from app.services import recommendation_history_service as service


class Result:
    def __init__(self, rows): self.rows=rows
    def mappings(self): return self
    def one_or_none(self): return self.rows[0] if self.rows else None
    def all(self): return self.rows


def setup(monkeypatch, *, consent=True, sessions=(), tasks=(), periods=()):
    calls=[]
    monkeypatch.setattr(service,'utc_now',lambda:datetime(2026,11,27,12))
    results=iter([[{'user_id':7,'timezone_name':'Asia/Colombo','consent':consent}],sessions,tasks,periods])
    def query(sql,params):
        calls.append((sql,params))
        return Result(next(results))
    monkeypatch.setattr(service,'execute',query)
    return calls


def test_invalid_owner(monkeypatch):
    calls=setup(monkeypatch)
    with pytest.raises(ValueError): service.collect_verified_history(True)
    assert not calls


def test_consent_required_before_history_query(monkeypatch):
    calls=setup(monkeypatch,consent=False)
    with pytest.raises(ValueError,match='consent'): service.collect_verified_history(7)
    assert len(calls)==1


def test_empty_history(monkeypatch):
    setup(monkeypatch)
    result=service.collect_verified_history(7)
    assert result['history_start_date'] is None
    assert result['verified_session_count']==0
    assert result['active_dates']==()


def test_timezone_and_unique_dates(monkeypatch):
    setup(monkeypatch,sessions=[{'opened_at_utc':datetime(2026,11,24,20)},
        {'opened_at_utc':datetime(2026,11,25,1)},
        {'opened_at_utc':datetime(2026,11,26,20)}])
    result=service.collect_verified_history(7)
    assert result['active_dates']==(date(2026,11,25),date(2026,11,27))
    assert result['sessions'][0]['local_start_hour']==1
    assert result['verified_session_count']==3


def test_queries_scoped_and_verified(monkeypatch):
    calls=setup(monkeypatch)
    service.collect_verified_history(7)
    assert all(params['uid']==7 for sql,params in calls)
    sql=calls[1][0]
    for condition in ("mt.user_id=:uid", "ws.session_state='FINALIZED'", "wl.verification_state='VERIFIED'", "wl.actual_study_minutes>0", "pp.user_id=:uid", "te.event_state='NEEDS_REVIEW'"):
        assert condition in sql
    assert 'student_note' not in sql and 'work_log_revisions' not in sql
    assert "pp.period_status='CLOSED'" in calls[3][0]


def test_tasks_and_periods_preserved(monkeypatch):
    setup(monkeypatch,tasks=[{'task_id':3}],periods=[{'review_id':8}])
    result=service.collect_verified_history(7)
    assert result['tasks']==({'task_id':3},)
    assert result['completed_periods']==({'review_id':8},)
