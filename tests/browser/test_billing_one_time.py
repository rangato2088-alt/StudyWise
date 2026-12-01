import json
from uuid import uuid4
import pytest
from test_billing_event import app, students, browser_student, billing, signed
from app.services.billing_checkout_service import stage_checkout
from app.services.billing_one_time_service import stage_one_time_payment
from app.services.schedule_persistence_service import execute
from app.extensions import db

@pytest.fixture
def settlement(billing,signed):
    uid,pid=billing
    execute("UPDATE billing_prices SET billing_interval='ONE_TIME' WHERE billing_price_id=:p",dict(p=pid))
    cid=stage_checkout(uid,pid)
    event=dict(id='evt_'+uuid4().hex,type='payment.succeeded',user_id=uid,checkout_id=cid,amount_minor_units=50000,currency_code='LKR',payment_ref='pay_'+uuid4().hex)
    def args(**changes):
        return signed(json.dumps(dict(event,**changes)).encode())
    return event,args,pid

def test_settle(settlement):
    e,args,_=settlement
    grant=stage_one_time_payment(*args())
    row=execute('''SELECT t.payment_status,c.checkout_status,g.entitlement_status,pe.processing_state FROM paid_entitlements g JOIN payment_transactions t ON t.payment_id=g.one_time_payment_id JOIN checkout_sessions c ON c.checkout_id=t.checkout_id JOIN entitlement_provider_events ep ON ep.entitlement_id=g.entitlement_id JOIN payment_provider_events pe ON pe.provider_event_id=ep.provider_event_id WHERE g.entitlement_id=:g''',dict(g=grant)).one()
    assert tuple(row)==('SUCCEEDED','COMPLETED','ACTIVE','APPLIED')

def test_idempotent(settlement):
    _,args,_=settlement
    payload=args(); assert stage_one_time_payment(*payload)==stage_one_time_payment(*payload)

@pytest.mark.parametrize('changes',[{'amount_minor_units':1},{'currency_code':'USD'},{'amount_minor_units':True},{'type':'payment.failed'},{'payment_ref':''}])
def test_invalid(settlement,changes):
    e,args,_=settlement
    with pytest.raises(ValueError): stage_one_time_payment(*args(**changes))
    assert execute('SELECT COUNT(*) FROM payment_transactions WHERE checkout_id=:c',dict(c=e['checkout_id'])).scalar_one()==0

def test_recurring_rejected(settlement):
    _,args,pid=settlement
    execute("UPDATE billing_prices SET billing_interval='MONTHLY' WHERE billing_price_id=:p",dict(p=pid))
    with pytest.raises(ValueError): stage_one_time_payment(*args())

def test_duplicate_new_event(settlement):
    _,args,_=settlement
    stage_one_time_payment(*args())
    with pytest.raises(ValueError): stage_one_time_payment(*args(id='evt_'+uuid4().hex))

def test_expired(settlement):
    e,args,_=settlement
    execute("UPDATE checkout_sessions SET checkout_status='EXPIRED' WHERE checkout_id=:c",dict(c=e['checkout_id']))
    with pytest.raises(ValueError): stage_one_time_payment(*args())
