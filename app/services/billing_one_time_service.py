"""Sandbox one-time settlement. Caller must commit on success or roll back on any error."""
import re
from app.services.billing_event_service import verify_event, stage_verified_event
from app.services.billing_checkout_service import PROVIDER, PRODUCT
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute, utc_now


def stage_one_time_payment(raw, timestamp, signature):
    event, _ = verify_event(raw, timestamp, signature)
    if event['type'] != 'payment.succeeded':
        raise ValueError('Unsupported settlement event.')
    for key in ('user_id','checkout_id','amount_minor_units'):
        if type(event.get(key)) is not int or not 0 < event[key] < 2**64:
            raise ValueError('Invalid settlement identifier or amount.')
    ref = event.get('payment_ref')
    currency = event.get('currency_code')
    if not isinstance(ref,str) or not re.fullmatch(r'[a-z0-9][a-z0-9_.:-]{0,254}',ref):
        raise ValueError('Invalid payment reference.')
    if not isinstance(currency,str) or not re.fullmatch('[A-Z]{3}',currency):
        raise ValueError('Invalid currency.')
    uid=event['user_id']; cid=event['checkout_id']
    lock_student(uid)
    p=dict(uid=uid,cid=cid,provider=PROVIDER,ref=ref,amount=event['amount_minor_units'],currency=currency,now=utc_now(),code=PRODUCT)
    checkout=execute('''SELECT c.checkout_status,c.expires_at_utc,p.amount_minor_units,p.currency_code,p.billing_interval,b.product_code
      FROM checkout_sessions c JOIN billing_prices p ON p.billing_price_id=c.billing_price_id
      JOIN billing_products b ON b.billing_product_id=p.billing_product_id
      WHERE c.checkout_id=:cid AND c.user_id=:uid AND c.provider_name=:provider FOR UPDATE''',p).mappings().one_or_none()
    if checkout is None: raise LookupError('Checkout not found.')
    if checkout['billing_interval']!='ONE_TIME' or checkout['product_code']!=PRODUCT or checkout['amount_minor_units']!=p['amount'] or checkout['currency_code']!=currency:
        raise ValueError('Settlement does not match checkout.')
    record=stage_verified_event(raw,timestamp,signature)
    p['eid']=record['provider_event_id']
    if record['processing_state']=='APPLIED':
        existing=execute('''SELECT e.entitlement_id FROM paid_entitlements e JOIN entitlement_provider_events ep ON ep.entitlement_id=e.entitlement_id
          JOIN payment_transactions t ON t.payment_id=e.one_time_payment_id
          WHERE ep.provider_event_id=:eid AND ep.effect_kind='ACTIVATE' AND t.checkout_id=:cid AND t.provider_name=:provider AND t.provider_payment_ref=:ref''',p).scalar_one_or_none()
        if existing is None: raise ValueError('Event already used.')
        return existing
    if record['processing_state']!='VERIFIED' or checkout['checkout_status']!='PENDING' or checkout['expires_at_utc'] is None or checkout['expires_at_utc']<=p['now']:
        raise ValueError('Checkout or event is not payable.')
    if execute('SELECT payment_id FROM payment_transactions WHERE checkout_id=:cid OR (provider_name=:provider AND provider_payment_ref=:ref) FOR UPDATE',p).first() is not None:
        raise ValueError('Payment already exists.')
    p['payment']=execute('''INSERT INTO payment_transactions (checkout_id,provider_name,provider_payment_ref,amount_minor_units,currency_code,payment_status,paid_at_utc)
       VALUES (:cid,:provider,:ref,:amount,:currency,'SUCCEEDED',:now)''',p).lastrowid
    p['grant']=execute('''INSERT INTO paid_entitlements (one_time_payment_id,entitlement_code,entitlement_status,starts_at_utc)
       VALUES (:payment,:code,'ACTIVE',:now)''',p).lastrowid
    execute("INSERT INTO entitlement_provider_events (entitlement_id,provider_event_id,effect_kind,recorded_at_utc) VALUES (:grant,:eid,'ACTIVATE',:now)",p)
    execute("UPDATE checkout_sessions SET checkout_status='COMPLETED' WHERE checkout_id=:cid",p)
    execute("UPDATE payment_provider_events SET processing_state='APPLIED',processed_at_utc=:now WHERE provider_event_id=:eid",p)
    return p['grant']
