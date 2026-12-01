import json
from datetime import datetime,timedelta
from uuid import uuid4
import pytest
from test_billing_event import app,students,browser_student,billing,signed
from app.services.billing_checkout_service import stage_checkout
from app.services.billing_subscription_service import stage_subscription_payment,cycle_end
from app.services.schedule_persistence_service import execute,utc_now

@pytest.fixture
def recurring(billing,signed):
    uid,pid=billing
    e=dict(id='evt_'+uuid4().hex,type='subscription.started',user_id=uid,checkout_id=stage_checkout(uid,pid),amount_minor_units=50000,currency_code='LKR',subscription_ref='sub_'+uuid4().hex,payment_ref='pay_'+uuid4().hex,period_number=1)
    def args(**changes): return signed(json.dumps(dict(e,**changes)).encode())
    def renewal(**changes):
        r=dict(e,id='evt_'+uuid4().hex,type='subscription.renewed',payment_ref='pay_'+uuid4().hex,period_number=2); del r['checkout_id']; r.update(changes)
        return signed(json.dumps(r).encode())
    return e,args,renewal

def test_initial(recurring):
    e,args,_=recurring; g=stage_subscription_payment(*args())
    row=execute('''SELECT s.subscription_status,b.period_state,t.payment_status,g.entitlement_status,c.checkout_status FROM paid_entitlements g JOIN subscriptions s ON s.subscription_id=g.subscription_id JOIN subscription_billing_periods b ON b.subscription_id=s.subscription_id JOIN payment_transactions t ON t.payment_id=b.payment_id JOIN checkout_sessions c ON c.checkout_id=:cid WHERE g.entitlement_id=:g''',dict(g=g,cid=e['checkout_id'])).one()
    assert tuple(row)==('ACTIVE','PAID','SUCCEEDED','ACTIVE','COMPLETED')

def test_retry(recurring):
    _,args,_=recurring; a=args(); assert stage_subscription_payment(*a)==stage_subscription_payment(*a)

@pytest.mark.parametrize('changes',[dict(amount_minor_units=1),dict(currency_code='USD'),dict(period_number=2),dict(subscription_ref='')])
def test_invalid(recurring,changes):
    e,args,_=recurring
    with pytest.raises(ValueError): stage_subscription_payment(*args(**changes))
    assert execute('SELECT COUNT(*) FROM subscriptions WHERE user_id=:u',dict(u=e['user_id'])).scalar_one()==0

def test_early_renewal(recurring):
    _,args,renew=recurring; stage_subscription_payment(*args())
    with pytest.raises(ValueError,match='too early'): stage_subscription_payment(*renew())

def test_renewal(recurring):
    e,args,renew=recurring; g=stage_subscription_payment(*args()); p=dict(ref=e['subscription_ref'],end=utc_now()+timedelta(hours=1),start=utc_now()-timedelta(days=29))
    execute('UPDATE subscription_billing_periods b JOIN subscriptions s ON s.subscription_id=b.subscription_id SET b.start_at_utc=:start,b.end_at_utc=:end WHERE s.provider_subscription_ref=:ref',p)
    a=renew(); assert stage_subscription_payment(*a)==g; assert stage_subscription_payment(*a)==g
    assert execute('SELECT COUNT(*) FROM subscription_billing_periods b JOIN subscriptions s ON s.subscription_id=b.subscription_id WHERE s.provider_subscription_ref=:ref',p).scalar_one()==2
    with pytest.raises(ValueError): stage_subscription_payment(*renew())

def test_cancelled(recurring):
    e,args,renew=recurring; stage_subscription_payment(*args()); execute('UPDATE subscriptions SET cancel_at_period_end=1 WHERE provider_subscription_ref=:r',dict(r=e['subscription_ref']))
    with pytest.raises(ValueError,match='not renewable'): stage_subscription_payment(*renew())

def test_calendar_boundaries():
    assert cycle_end(datetime(2024,1,31),'MONTHLY')==datetime(2024,2,29)
    assert cycle_end(datetime(2024,2,29),'YEARLY')==datetime(2025,2,28)
