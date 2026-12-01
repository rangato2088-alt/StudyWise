"""Sandbox recurring settlement. Caller must commit success or roll back any error."""
import re
from calendar import monthrange
from datetime import timedelta
from app.services.billing_event_service import verify_event, stage_verified_event
from app.services.billing_checkout_service import PROVIDER, PRODUCT
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute, utc_now


def cycle_end(start, interval):
    if interval not in ('MONTHLY','YEARLY'):
        raise ValueError('Recurring price required.')
    year, month = divmod(start.year * 12 + start.month - 1 + (1 if interval=='MONTHLY' else 12), 12)
    return start.replace(year=year, month=month+1, day=min(start.day,monthrange(year,month+1)[1]))


def stage_subscription_payment(raw, timestamp, signature):
    e,_=verify_event(raw,timestamp,signature)
    initial=e['type']=='subscription.started'
    if not initial and e['type']!='subscription.renewed':
        raise ValueError('Unsupported subscription event.')
    for k in ('user_id','amount_minor_units','period_number')+ (('checkout_id',) if initial else ()):
        if type(e.get(k)) is not int or not 0<e[k]<2**64:
            raise ValueError('Invalid subscription identifier or amount.')
    if e['period_number']>4294967295 or initial!=(e['period_number']==1):
        raise ValueError('Invalid billing cycle.')
    for k in ('subscription_ref','payment_ref'):
        if not isinstance(e.get(k),str) or not re.fullmatch(r'[a-z0-9][a-z0-9_.:-]{0,254}',e[k]):
            raise ValueError('Invalid provider reference.')
    if not isinstance(e.get('currency_code'),str) or not re.fullmatch('[A-Z]{3}',e['currency_code']):
        raise ValueError('Invalid currency.')
    if not initial and 'checkout_id' in e:
        raise ValueError('Renewal cannot specify checkout.')
    lock_student(e['user_id'])
    p=dict(uid=e['user_id'],provider=PROVIDER,code=PRODUCT,now=utc_now(),ref=e['subscription_ref'],payref=e['payment_ref'],amount=e['amount_minor_units'],currency=e['currency_code'],number=e['period_number'],cid=e.get('checkout_id'))
    if initial:
        price=execute('''SELECT c.checkout_status,c.expires_at_utc,c.billing_price_id,p.billing_interval,p.amount_minor_units,p.currency_code,b.product_code FROM checkout_sessions c JOIN billing_prices p ON p.billing_price_id=c.billing_price_id JOIN billing_products b ON b.billing_product_id=p.billing_product_id WHERE c.checkout_id=:cid AND c.user_id=:uid AND c.provider_name=:provider FOR UPDATE''',p).mappings().one_or_none()
    else:
        price=execute('''SELECT s.subscription_id,s.subscription_status,s.cancel_at_period_end,p.billing_interval,p.amount_minor_units,p.currency_code,b.product_code FROM subscriptions s JOIN billing_prices p ON p.billing_price_id=s.billing_price_id JOIN billing_products b ON b.billing_product_id=p.billing_product_id WHERE s.user_id=:uid AND s.provider_name=:provider AND s.provider_subscription_ref=:ref FOR UPDATE''',p).mappings().one_or_none()
    if price is None: raise LookupError('Subscription or checkout not found.')
    if price['billing_interval'] not in ('MONTHLY','YEARLY') or price['product_code']!=PRODUCT or price['amount_minor_units']!=p['amount'] or price['currency_code']!=p['currency']:
        raise ValueError('Payment does not match recurring price.')
    record=stage_verified_event(raw,timestamp,signature); p['eid']=record['provider_event_id']
    if record['processing_state']=='APPLIED':
        grant=execute('''SELECT g.entitlement_id FROM paid_entitlements g JOIN subscriptions s ON s.subscription_id=g.subscription_id JOIN entitlement_provider_events ep ON ep.entitlement_id=g.entitlement_id JOIN subscription_billing_periods b ON b.subscription_id=s.subscription_id JOIN payment_transactions t ON t.payment_id=b.payment_id WHERE s.user_id=:uid AND s.provider_name=:provider AND s.provider_subscription_ref=:ref AND ep.provider_event_id=:eid AND b.period_number=:number AND t.provider_payment_ref=:payref''',p).scalar_one_or_none()
        if grant is None: raise ValueError('Event already used.')
        return grant
    if record['processing_state']!='VERIFIED': raise ValueError('Event not payable.')
    if execute('SELECT payment_id FROM payment_transactions WHERE provider_name=:provider AND provider_payment_ref=:payref FOR UPDATE',p).first(): raise ValueError('Payment already exists.')
    if initial:
        if price['checkout_status']!='PENDING' or not price['expires_at_utc'] or price['expires_at_utc']<=p['now']:
            raise ValueError('Checkout not payable.')
        if execute('SELECT subscription_id FROM subscriptions WHERE provider_name=:provider AND provider_subscription_ref=:ref FOR UPDATE',p).first(): raise ValueError('Subscription already exists.')
        if execute("SELECT subscription_id FROM subscriptions WHERE user_id=:uid AND provider_name=:provider AND subscription_status IN ('ACTIVE','PENDING','PAST_DUE') FOR UPDATE",p).first(): raise ValueError('Existing subscription requires review.')
        p['price']=price['billing_price_id']; p['start']=p['now']; p['end']=cycle_end(p['start'],price['billing_interval'])
        p['sid']=execute("INSERT INTO subscriptions (user_id,billing_price_id,provider_name,provider_subscription_ref,subscription_status) VALUES (:uid,:price,:provider,:ref,'ACTIVE')",p).lastrowid
    else:
        if price['subscription_status']!='ACTIVE' or price['cancel_at_period_end']: raise ValueError('Subscription not renewable.')
        p['sid']=price['subscription_id']
        last=execute('SELECT period_number,end_at_utc,period_state FROM subscription_billing_periods WHERE subscription_id=:sid ORDER BY period_number DESC LIMIT 1 FOR UPDATE',p).mappings().one_or_none()
        if last is None or last['period_state']!='PAID' or p['number']!=last['period_number']+1: raise ValueError('Unexpected billing cycle.')
        if p['now']<last['end_at_utc']-timedelta(days=1): raise ValueError('Renewal too early.')
        p['start']=max(p['now'],last['end_at_utc']); p['end']=cycle_end(p['start'],price['billing_interval'])
        p['grant']=execute("SELECT entitlement_id FROM paid_entitlements WHERE subscription_id=:sid AND entitlement_code=:code AND entitlement_status='ACTIVE' FOR UPDATE",p).scalar_one_or_none()
        if p['grant'] is None: raise ValueError('No renewable entitlement.')
    # Both initial and renewal payments use subscription_id to satisfy the existing access gate.
    p['payment']=execute("INSERT INTO payment_transactions (subscription_id,provider_name,provider_payment_ref,amount_minor_units,currency_code,payment_status,paid_at_utc) VALUES (:sid,:provider,:payref,:amount,:currency,'SUCCEEDED',:now)",p).lastrowid
    execute("INSERT INTO subscription_billing_periods (subscription_id,period_number,start_at_utc,end_at_utc,payment_id,period_state) VALUES (:sid,:number,:start,:end,:payment,'PAID')",p)
    if initial:
        p['grant']=execute("INSERT INTO paid_entitlements (subscription_id,entitlement_code,entitlement_status,starts_at_utc,ends_at_utc) VALUES (:sid,:code,'ACTIVE',:start,:end)",p).lastrowid
        execute("UPDATE checkout_sessions SET checkout_status='COMPLETED' WHERE checkout_id=:cid",p)
    else:
        execute('UPDATE paid_entitlements SET ends_at_utc=:end WHERE entitlement_id=:grant',p)
    execute('INSERT INTO entitlement_provider_events (entitlement_id,provider_event_id,effect_kind,recorded_at_utc) VALUES (:grant,:eid,:effect,:now)',dict(p,effect='ACTIVATE' if initial else 'EXTEND'))
    execute("UPDATE payment_provider_events SET processing_state='APPLIED',processed_at_utc=:now WHERE provider_event_id=:eid",p)
    return p['grant']
