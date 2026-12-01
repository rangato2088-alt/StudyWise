"""MySQL checkout foundation checks; all billing rows rolled back."""
from datetime import timedelta
import pytest
from test_what_if_scenario_management import app, students, browser_student
from app.extensions import db
from app.services.schedule_persistence_service import execute, utc_now
from app.services import billing_checkout_service as svc

@pytest.fixture
def billing(browser_student, monkeypatch):
    from flask import current_app
    db.session.rollback()
    monkeypatch.setitem(current_app.config,'STUDYWISE_SANDBOX_BILLING',True)
    uid=browser_student['user_id']; now=utc_now()
    try:
        # Reuse the unique product if present; all changes are rolled back.
        execute("INSERT INTO billing_products (product_code,title,is_enabled) VALUES (:code,'Premium',1) ON DUPLICATE KEY UPDATE is_enabled=1",dict(code=svc.PRODUCT))
        product=execute('SELECT billing_product_id FROM billing_products WHERE product_code=:code',dict(code=svc.PRODUCT)).scalar_one()
        pid=execute("INSERT INTO billing_prices (billing_product_id,amount_minor_units,currency_code,billing_interval,valid_from_utc,is_available) VALUES (:p,50000,'LKR','MONTHLY',:n,1)",dict(p=product,n=now-timedelta(minutes=1))).lastrowid
        yield uid,pid
    finally:
        db.session.rollback()


def test_catalog(billing):
    uid,pid=billing
    assert any(r['billing_price_id']==pid and r['amount_minor_units']==50000 for r in svc.catalog())


def test_pending(billing):
    uid,pid=billing
    cid=svc.stage_checkout(uid,pid)
    row=svc.owned_checkout(uid,cid)
    assert row['checkout_status']=='PENDING' and row['currency_code']=='LKR' and row['billing_interval']=='MONTHLY'
    assert row['expires_at_utc']>utc_now()
    assert execute('SELECT COUNT(*) FROM payment_transactions WHERE checkout_id=:c',dict(c=cid)).scalar_one()==0


def test_retry(billing):
    uid,pid=billing
    assert svc.stage_checkout(uid,pid)==svc.stage_checkout(uid,pid)


def test_foreign_read(billing):
    uid,pid=billing
    assert svc.owned_checkout(0,svc.stage_checkout(uid,pid)) is None


def test_disabled(billing,monkeypatch):
    from flask import current_app
    monkeypatch.setitem(current_app.config,'STUDYWISE_SANDBOX_BILLING',False)
    with pytest.raises(PermissionError): svc.stage_checkout(*billing)

@pytest.mark.parametrize('change',('is_available=0','valid_from_utc=DATE_ADD(UTC_TIMESTAMP(3),INTERVAL 1 DAY)','valid_until_utc=UTC_TIMESTAMP(3)'))
def test_unavailable(billing,change):
    uid,pid=billing
    execute('UPDATE billing_prices SET '+change+' WHERE billing_price_id=:p',dict(p=pid))
    with pytest.raises(ValueError): svc.stage_checkout(uid,pid)


def test_expired_checkout(billing):
    uid,pid=billing
    cid=svc.stage_checkout(uid,pid)
    execute('UPDATE checkout_sessions SET expires_at_utc=:n WHERE checkout_id=:c',dict(n=utc_now()-timedelta(seconds=1),c=cid))
    assert svc.stage_checkout(uid,pid)!=cid
    assert svc.owned_checkout(uid,cid)['checkout_status']=='EXPIRED'


def test_invalid_id(billing):
    with pytest.raises(ValueError): svc.stage_checkout(billing[0],True)
