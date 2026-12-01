"""HTTP route and template tests; mock transaction boundary, no real charges."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from flask import Flask, Blueprint
from flask_wtf.csrf import CSRFProtect
from pathlib import Path
from app.routes import billing as route
from app.services import session_service
from app.routes import planning

@pytest.fixture
def ui(monkeypatch):
    app=Flask(__name__,template_folder=str(Path(route.__file__).resolve().parents[1]/'templates'))
    app.config.update(TESTING=True,SECRET_KEY='test-only',STUDYWISE_SANDBOX_BILLING=True)
    CSRFProtect(app)
    auth=Blueprint('auth',__name__)
    auth.add_url_rule('/login','login',lambda:'login')
    rec=Blueprint('recommendations',__name__)
    rec.add_url_rule('/recommendations/','index',lambda:'recommendations')
    app.register_blueprint(auth); app.register_blueprint(rec); app.register_blueprint(route.billing_bp)
    monkeypatch.setattr(session_service,'get_authenticated_user',lambda:SimpleNamespace(user_id=42))
    monkeypatch.setattr(planning,'is_onboarding_complete',lambda uid:True)
    session=Mock(); monkeypatch.setattr(route,'db',SimpleNamespace(session=session))
    monkeypatch.setattr(route,'catalog',lambda:({'billing_price_id':7,'title':'Premium','amount_minor_units':129900,'currency_code':'LKR','billing_interval':'MONTHLY'},))
    monkeypatch.setattr(route,'owned_history',lambda uid:((),()))
    monkeypatch.setattr(route,'check_recommendation_access',lambda uid:{'allowed':False,'decision_code':'NO_ENTITLEMENT'})
    client=app.test_client()
    return app,client,session

def token(client):
    import re
    response=client.get('/billing/')
    assert response.status_code==200
    return re.search(rb'name="csrf_token" value="([^"]+)"',response.data).group(1).decode()

def test_catalog(ui):
    app,c,s=ui
    body=c.get('/billing/').data
    assert b'LKR 1,299.00' in body and b'No real money' in body and b'Verified paid access required' in body
    s.rollback.assert_called()

def test_guest(ui,monkeypatch):
    monkeypatch.setattr(session_service,'get_authenticated_user',lambda:None)
    assert ui[1].get('/billing/').status_code==302

def test_checkout_csrf(ui,monkeypatch):
    mock=Mock(); monkeypatch.setattr(route,'stage_checkout',mock)
    assert ui[1].post('/billing/checkout',data={'price_id':7}).status_code==400
    mock.assert_not_called()

def test_checkout_owner(ui,monkeypatch):
    app,c,s=ui; mock=Mock(return_value=99); monkeypatch.setattr(route,'stage_checkout',mock)
    r=c.post('/billing/checkout',data={'csrf_token':token(c),'price_id':7,'user_id':999,'amount':1})
    assert r.status_code==303 and r.location.endswith('/99')
    mock.assert_called_once_with(42,7); s.commit.assert_called_once()

def test_checkout_disabled(ui,monkeypatch):
    app,c,s=ui; csrf=token(c); app.config['STUDYWISE_SANDBOX_BILLING']=False
    mock=Mock(); monkeypatch.setattr(route,'stage_checkout',mock)
    assert c.post('/billing/checkout',data={'csrf_token':csrf,'price_id':7}).status_code==403
    mock.assert_not_called(); s.commit.assert_not_called()

def test_checkout_foreign(ui,monkeypatch):
    mock=Mock(return_value=None); monkeypatch.setattr(route,'owned_checkout',mock)
    assert ui[1].get('/billing/checkout/99').status_code==404
    mock.assert_called_once_with(42,99)

def test_checkout_expired(ui,monkeypatch):
    monkeypatch.setattr(route,'owned_checkout',lambda uid,cid:dict(checkout_id=cid,checkout_status='PENDING',expires_at_utc=datetime.now()-timedelta(days=1),amount_minor_units=100,currency_code='USD',billing_interval='ONE_TIME'))
    r=ui[1].get('/billing/checkout/99'); assert r.status_code==200 and b'Status: Expired' in r.data

def test_cancel_confirmation(ui,monkeypatch):
    app,c,s=ui; mock=Mock(); monkeypatch.setattr(route,'stage_student_cancellation',mock)
    assert c.post('/billing/subscriptions/5/cancel',data={'csrf_token':token(c)}).status_code==400
    mock.assert_not_called()

def test_cancel_owner(ui,monkeypatch):
    app,c,s=ui; mock=Mock(); monkeypatch.setattr(route,'stage_student_cancellation',mock)
    assert c.post('/billing/subscriptions/5/cancel',data={'csrf_token':token(c),'confirmed':'yes','user_id':999}).status_code==303
    mock.assert_called_once_with(42,5); s.commit.assert_called_once()

def test_cancel_foreign(ui,monkeypatch):
    app,c,s=ui; monkeypatch.setattr(route,'stage_student_cancellation',Mock(side_effect=LookupError()))
    assert c.post('/billing/subscriptions/5/cancel',data={'csrf_token':token(c),'confirmed':'yes'}).status_code==404
    s.commit.assert_not_called()
