"""Local payment demo security, amount authority and replay regression tests."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
import pytest
from flask import Flask
from app.services import billing_demo_service as service


@pytest.fixture
def local(monkeypatch):
    app = Flask(__name__)
    app.config.update(STUDYWISE_SANDBOX_BILLING=True,
                      STUDYWISE_LOCAL_PAYMENT_DEMO=True,
                      STUDYWISE_SANDBOX_WEBHOOK_SECRET='a'*64)
    now = datetime(2026, 11, 28, 12)
    row = dict(checkout_status='PENDING', expires_at_utc=now+timedelta(minutes=30),
               amount_minor_units=299000, currency_code='LKR', billing_interval='MONTHLY')
    monkeypatch.setattr(service, 'utc_now', lambda: now)
    monkeypatch.setattr(service, 'lock_student', Mock())
    monkeypatch.setattr(service, 'owned_checkout', Mock(return_value=row))
    monkeypatch.setattr(service, 'stage_subscription_payment', Mock())
    monkeypatch.setattr(service, 'stage_one_time_payment', Mock())
    return app, row, now


def test_server_price_and_signed_event(local):
    app, row, now = local
    with app.test_request_context('/?amount=1&user_id=999', base_url='http://127.0.0.1:5000', environ_base={'REMOTE_ADDR':'127.0.0.1'}):
        assert service.stage_demo_payment(42, 7) is True
        raw, timestamp, signature = service.stage_subscription_payment.call_args.args
        event = json.loads(raw)
        assert event['user_id'] == 42 and event['checkout_id'] == 7
        assert event['amount_minor_units'] == 299000 and event['currency_code'] == 'LKR'
        assert event['type'] == 'subscription.started' and event['period_number'] == 1
        assert timestamp == str(int(now.replace(tzinfo=timezone.utc).timestamp()))
        assert hmac.compare_digest(signature,hmac.new(b'a'*64,timestamp.encode()+b'.'+raw,hashlib.sha256).hexdigest())
        service.owned_checkout.assert_called_once_with(42, 7)
        service.stage_one_time_payment.assert_not_called()


@pytest.mark.parametrize('flag',['STUDYWISE_SANDBOX_BILLING','STUDYWISE_LOCAL_PAYMENT_DEMO','STUDYWISE_SANDBOX_WEBHOOK_SECRET'])
def test_disabled(local,flag):
    app, _, _ = local
    app.config[flag]=False
    with app.test_request_context(base_url='http://localhost',environ_base={'REMOTE_ADDR':'127.0.0.1'}):
        with pytest.raises(PermissionError): service.stage_demo_payment(42,7)
        service.owned_checkout.assert_not_called()


@pytest.mark.parametrize('host,addr',[('localhost','192.0.2.2'),('external.example','127.0.0.1')])
def test_nonlocal_denied(local,host,addr):
    app, _, _ = local
    with app.test_request_context(base_url='http://'+host,environ_base={'REMOTE_ADDR':addr}):
        with pytest.raises(PermissionError): service.stage_demo_payment(42,7)
        service.owned_checkout.assert_not_called()


@pytest.mark.parametrize('state',['EXPIRED','CANCELED','COMPLETED'])
def test_terminal_checkout(local,state):
    app,row,_=local
    row['checkout_status']=state
    with app.test_request_context(base_url='http://localhost',environ_base={'REMOTE_ADDR':'127.0.0.1'}):
        if state=='COMPLETED': assert service.stage_demo_payment(42,7) is False
        else:
            with pytest.raises(ValueError): service.stage_demo_payment(42,7)
        service.stage_subscription_payment.assert_not_called()


def test_foreign_checkout_denied(local):
    app,_,_=local
    service.owned_checkout.return_value=None
    with app.test_request_context(base_url='http://localhost',environ_base={'REMOTE_ADDR':'127.0.0.1'}):
        with pytest.raises(LookupError): service.stage_demo_payment(42,7)
        service.stage_subscription_payment.assert_not_called()


def test_one_time_uses_verified_pipeline(local):
    app,row,_=local
    row['billing_interval']='ONE_TIME'
    with app.test_request_context(base_url='http://localhost',environ_base={'REMOTE_ADDR':'127.0.0.1'}):
        assert service.stage_demo_payment(42,7) is True
        event=json.loads(service.stage_one_time_payment.call_args.args[0])
        assert event['type']=='payment.succeeded' and 'period_number' not in event
        service.stage_subscription_payment.assert_not_called()
