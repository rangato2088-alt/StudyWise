import hashlib
import hmac
import json
from datetime import timezone
from uuid import uuid4
import pytest
from flask import current_app
from test_billing_checkout import app, students, browser_student, billing
from app.extensions import db
from app.services.schedule_persistence_service import execute, utc_now
from app.services import billing_event_service as svc

SECRET='test-only-secret-'+'x'*32

@pytest.fixture
def signed(billing,monkeypatch):
    monkeypatch.setitem(current_app.config,'STUDYWISE_SANDBOX_WEBHOOK_SECRET',SECRET)
    ref='evt_'+uuid4().hex
    def make(raw=None,offset=0):
        if raw is None: raw=json.dumps({'id':ref,'type':'payment.succeeded'}).encode()
        ts=str(int(utc_now().replace(tzinfo=timezone.utc).timestamp())+offset)
        sig=hmac.new(SECRET.encode(),ts.encode()+b'.'+raw,hashlib.sha256).hexdigest()
        return raw,ts,sig
    return make

def test_verified(signed):
    row=svc.stage_verified_event(*signed())
    assert row['signature_verified']==1 and row['processing_state']=='VERIFIED'
    assert execute('SELECT processed_at_utc FROM payment_provider_events WHERE provider_event_id=:id',dict(id=row['provider_event_id'])).scalar_one() is None

def test_retry(signed):
    args=signed()
    assert svc.stage_verified_event(*args)==svc.stage_verified_event(*args)

def test_conflict(signed):
    args=signed(); svc.stage_verified_event(*args)
    event=json.loads(args[0]); event['type']='payment.failed'
    with pytest.raises(ValueError): svc.stage_verified_event(*signed(json.dumps(event).encode()))

def test_tampered(signed):
    raw,ts,sig=signed()
    with pytest.raises(PermissionError): svc.stage_verified_event(raw+b' ',ts,sig)

@pytest.mark.parametrize('offset',[-301,301])
def test_stale(signed,offset):
    with pytest.raises(ValueError): svc.stage_verified_event(*signed(offset=offset))

def test_disabled(signed,monkeypatch):
    monkeypatch.setitem(current_app.config,'STUDYWISE_SANDBOX_BILLING',False)
    with pytest.raises(PermissionError): svc.stage_verified_event(*signed())

def test_missing_secret(signed,monkeypatch):
    monkeypatch.delitem(current_app.config,'STUDYWISE_SANDBOX_WEBHOOK_SECRET',raising=False)
    with pytest.raises(PermissionError): svc.stage_verified_event(*signed())

@pytest.mark.parametrize('raw',[b'{"id":"a","id":"b","type":"payment.succeeded"}',b'{"id":"a","type":"payment.succeeded","amount":NaN}'])
def test_invalid_json(signed,raw):
    with pytest.raises(ValueError): svc.stage_verified_event(*signed(raw))
