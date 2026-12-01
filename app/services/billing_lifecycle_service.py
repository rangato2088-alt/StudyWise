"""Sandbox lifecycle operations. Caller must commit success or roll back exceptions."""
import re
from flask import current_app
from app.services.billing_checkout_service import PROVIDER, PRODUCT
from app.services.billing_event_service import verify_event, stage_verified_event
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute, utc_now


def event_params(raw, timestamp, signature, kind, refs):
    e,_=verify_event(raw,timestamp,signature)
    if e['type']!=kind or type(e.get('user_id')) is not int or not 0<e['user_id']<2**64:
        raise ValueError('Invalid lifecycle event.')
    for key in refs:
        if not isinstance(e.get(key),str) or not re.fullmatch(r'[a-z0-9][a-z0-9_.:-]{0,254}',e[key]):
            raise ValueError('Invalid provider reference.')
    lock_student(e['user_id'])
    return e,dict(uid=e['user_id'],provider=PROVIDER,code=PRODUCT,now=utc_now())


def finish(p):
    execute("UPDATE payment_provider_events SET processing_state='APPLIED',processed_at_utc=:now WHERE provider_event_id=:eid",p)


def stage_cancellation(raw,timestamp,signature):
    e,p=event_params(raw,timestamp,signature,'subscription.canceled',('subscription_ref',))
    p['ref']=e['subscription_ref']
    s=execute('SELECT subscription_id,subscription_status,cancel_at_period_end FROM subscriptions WHERE user_id=:uid AND provider_name=:provider AND provider_subscription_ref=:ref FOR UPDATE',p).mappings().one_or_none()
    if s is None: raise LookupError('Subscription not found.')
    p['sid']=s['subscription_id']
    r=stage_verified_event(raw,timestamp,signature); p['eid']=r['provider_event_id']
    if r['processing_state']=='APPLIED': return p['sid']
    if r['processing_state']!='VERIFIED' or s['subscription_status']!='ACTIVE': raise ValueError('Subscription not cancellable.')
    execute('UPDATE subscriptions SET cancel_at_period_end=1,canceled_at_utc=COALESCE(canceled_at_utc,:now) WHERE subscription_id=:sid',p)
    execute("INSERT INTO entitlement_provider_events (entitlement_id,provider_event_id,effect_kind,recorded_at_utc) SELECT entitlement_id,:eid,'NO_CHANGE',:now FROM paid_entitlements WHERE subscription_id=:sid AND entitlement_code=:code",p)
    finish(p)
    return p['sid']


def stage_expiry(user_id):
    if current_app.config.get('STUDYWISE_SANDBOX_BILLING') is not True: raise PermissionError('Sandbox billing disabled.')
    lock_student(user_id)
    p=dict(uid=user_id,provider=PROVIDER,code=PRODUCT,now=utc_now())
    # No future paid cycle may be discarded by expiry.
    execute("""UPDATE subscriptions s SET s.subscription_status=CASE WHEN s.cancel_at_period_end=1 THEN 'CANCELED' ELSE 'EXPIRED' END
      WHERE s.user_id=:uid AND s.provider_name=:provider AND s.subscription_status IN ('ACTIVE','PAST_DUE')
      AND EXISTS (SELECT 1 FROM subscription_billing_periods b WHERE b.subscription_id=s.subscription_id AND b.period_state='PAID')
      AND NOT EXISTS (SELECT 1 FROM subscription_billing_periods b WHERE b.subscription_id=s.subscription_id AND b.period_state='PAID' AND b.end_at_utc>:now)""",p)
    return execute("""UPDATE paid_entitlements g JOIN subscriptions s ON s.subscription_id=g.subscription_id SET g.entitlement_status='EXPIRED'
      WHERE s.user_id=:uid AND s.provider_name=:provider AND s.subscription_status IN ('EXPIRED','CANCELED') AND g.entitlement_code=:code AND g.entitlement_status='ACTIVE' AND g.ends_at_utc<=:now""",p).rowcount


def stage_full_refund(raw,timestamp,signature):
    e,p=event_params(raw,timestamp,signature,'refund.succeeded',('payment_ref','refund_ref'))
    if type(e.get('amount_minor_units')) is not int or not 0<e['amount_minor_units']<2**64: raise ValueError('Invalid refund amount.')
    p.update(ref=e['payment_ref'],refund=e['refund_ref'],amount=e['amount_minor_units'],currency=e.get('currency_code'))
    t=execute('''SELECT t.payment_id,t.subscription_id,t.payment_status,t.amount_minor_units,t.currency_code FROM payment_transactions t LEFT JOIN checkout_sessions c ON c.checkout_id=t.checkout_id LEFT JOIN subscriptions s ON s.subscription_id=t.subscription_id WHERE t.provider_name=:provider AND t.provider_payment_ref=:ref AND (c.user_id=:uid OR s.user_id=:uid) FOR UPDATE''',p).mappings().one_or_none()
    if t is None: raise LookupError('Payment not found.')
    if t['amount_minor_units']!=p['amount'] or t['currency_code']!=p['currency']: raise ValueError('Only matching full refunds supported.')
    p.update(payment=t['payment_id'],sid=t['subscription_id'])
    r=stage_verified_event(raw,timestamp,signature); p['eid']=r['provider_event_id']
    previous=execute('SELECT refund_id,payment_id,refund_status FROM refund_transactions WHERE provider_name=:provider AND provider_refund_ref=:refund FOR UPDATE',p).mappings().one_or_none()
    if r['processing_state']=='APPLIED':
        if previous and previous['payment_id']==p['payment'] and previous['refund_status']=='SUCCEEDED': return previous['refund_id']
        raise ValueError('Event already used.')
    if r['processing_state']!='VERIFIED' or previous or t['payment_status']!='SUCCEEDED': raise ValueError('Payment not refundable or duplicate refund.')
    if p['sid'] is not None:
        # Only the latest cycle is supported: older-cycle refunds need separate policy.
        latest=execute('SELECT payment_id FROM subscription_billing_periods WHERE subscription_id=:sid ORDER BY period_number DESC LIMIT 1 FOR UPDATE',p).scalar_one_or_none()
        if latest!=p['payment']: raise ValueError('Historical cycle refund requires review.')
    rid=execute("INSERT INTO refund_transactions (payment_id,provider_name,provider_refund_ref,refund_amount_minor_units,refund_status) VALUES (:payment,:provider,:refund,:amount,'SUCCEEDED')",p).lastrowid
    execute("UPDATE payment_transactions SET payment_status='REFUNDED' WHERE payment_id=:payment",p)
    if p['sid'] is not None:
        execute("UPDATE subscription_billing_periods SET period_state='CANCELED' WHERE payment_id=:payment",p)
        execute("UPDATE subscriptions SET subscription_status='CANCELED',cancel_at_period_end=1,canceled_at_utc=COALESCE(canceled_at_utc,:now) WHERE subscription_id=:sid",p)
    condition='subscription_id=:sid' if p['sid'] is not None else 'one_time_payment_id=:payment'
    execute("INSERT INTO entitlement_provider_events (entitlement_id,provider_event_id,effect_kind,recorded_at_utc) SELECT entitlement_id,:eid,'REVOKE',:now FROM paid_entitlements WHERE "+condition+" AND entitlement_status IN ('ACTIVE','EXPIRED')",p)
    execute("UPDATE paid_entitlements SET entitlement_status='REVOKED' WHERE "+condition+" AND entitlement_status IN ('ACTIVE','EXPIRED')",p)
    finish(p)
    return rid
