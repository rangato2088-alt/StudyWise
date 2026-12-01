import json
from datetime import timedelta
from uuid import uuid4
import pytest
from test_billing_subscription import app,students,browser_student,billing,signed,recurring
from test_billing_one_time import settlement
from app.services.billing_subscription_service import stage_subscription_payment
from app.services.billing_one_time_service import stage_one_time_payment
from app.services.billing_lifecycle_service import stage_cancellation,stage_expiry,stage_full_refund
from app.services.schedule_persistence_service import execute,utc_now


def refund_args(e,signed,**changes):
    data=dict(id='evt_'+uuid4().hex,type='refund.succeeded',user_id=e['user_id'],payment_ref=e['payment_ref'],refund_ref='refund_'+uuid4().hex,amount_minor_units=e['amount_minor_units'],currency_code=e['currency_code'])
    data.update(changes)
    return signed(json.dumps(data).encode())


def status(g):
    return execute('SELECT entitlement_status FROM paid_entitlements WHERE entitlement_id=:g',dict(g=g)).scalar_one()


def cancel(e,signed):
    return signed(json.dumps(dict(id='evt_'+uuid4().hex,type='subscription.canceled',user_id=e['user_id'],subscription_ref=e['subscription_ref'])).encode())


def test_cancel(recurring,signed):
    e,args,renew=recurring; g=stage_subscription_payment(*args()); a=cancel(e,signed)
    sid=stage_cancellation(*a); assert stage_cancellation(*a)==sid
    assert status(g)=='ACTIVE'
    assert execute('SELECT cancel_at_period_end FROM subscriptions WHERE subscription_id=:s',dict(s=sid)).scalar_one()==1
    with pytest.raises(ValueError,match='not renewable'): stage_subscription_payment(*renew())


@pytest.mark.parametrize('canceled',[False,True])
def test_expiry(recurring,signed,canceled):
    e,args,_=recurring; g=stage_subscription_payment(*args()); p=dict(g=g,uid=e['user_id'],ref=e['subscription_ref'],start=utc_now()-timedelta(days=32),end=utc_now()-timedelta(days=1))
    if canceled: stage_cancellation(*cancel(e,signed))
    assert stage_expiry(e['user_id'])==0
    execute('UPDATE subscription_billing_periods b JOIN subscriptions s ON s.subscription_id=b.subscription_id SET b.start_at_utc=:start,b.end_at_utc=:end WHERE s.provider_subscription_ref=:ref',p)
    execute('UPDATE paid_entitlements SET starts_at_utc=:start,ends_at_utc=:end WHERE entitlement_id=:g',p)
    assert stage_expiry(e['user_id'])==1
    assert stage_expiry(e['user_id'])==0 and status(g)=='EXPIRED'
    assert execute('SELECT subscription_status FROM subscriptions WHERE provider_subscription_ref=:ref',p).scalar_one()==('CANCELED' if canceled else 'EXPIRED')


def test_one_time_refund(settlement,signed):
    e,args,_=settlement; g=stage_one_time_payment(*args()); a=refund_args(e,signed)
    rid=stage_full_refund(*a); assert stage_full_refund(*a)==rid
    assert status(g)=='REVOKED'
    assert execute('SELECT payment_status FROM payment_transactions WHERE provider_payment_ref=:r',dict(r=e['payment_ref'])).scalar_one()=='REFUNDED'


def test_subscription_refund(recurring,signed):
    e,args,renew=recurring; g=stage_subscription_payment(*args()); stage_full_refund(*refund_args(e,signed)); assert status(g)=='REVOKED'
    assert execute('SELECT subscription_status FROM subscriptions WHERE provider_subscription_ref=:r',dict(r=e['subscription_ref'])).scalar_one()=='CANCELED'
    with pytest.raises(ValueError,match='not renewable'): stage_subscription_payment(*renew())


@pytest.mark.parametrize('changes',[dict(amount_minor_units=1),dict(currency_code='USD'),dict(amount_minor_units=True)])
def test_invalid_refund(settlement,signed,changes):
    e,args,_=settlement; g=stage_one_time_payment(*args())
    with pytest.raises(ValueError): stage_full_refund(*refund_args(e,signed,**changes))
    assert status(g)=='ACTIVE'


def test_duplicate_refund(settlement,signed):
    e,args,_=settlement; stage_one_time_payment(*args()); stage_full_refund(*refund_args(e,signed))
    with pytest.raises(ValueError): stage_full_refund(*refund_args(e,signed))


def test_tampered_refund(settlement,signed):
    e,args,_=settlement; g=stage_one_time_payment(*args()); raw,ts,sig=refund_args(e,signed)
    with pytest.raises(PermissionError): stage_full_refund(raw+b' ',ts,sig)
    assert status(g)=='ACTIVE'
