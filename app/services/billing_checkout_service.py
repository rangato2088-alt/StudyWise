"""Sandbox checkout foundation. No provider calls or entitlement grants.
Caller owns transaction; commit only after successful request, rollback on error.
"""
from datetime import timedelta
from flask import current_app
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute, utc_now

PROVIDER = 'STUDYWISE_SANDBOX'
PRODUCT = 'PERSONALIZED_RECOMMENDATIONS'
PRICE_SQL = '''SELECT p.billing_price_id,p.amount_minor_units,p.currency_code,
 p.billing_interval,b.title FROM billing_prices p JOIN billing_products b
 ON b.billing_product_id=p.billing_product_id WHERE b.product_code=:code
 AND b.is_enabled=1 AND p.is_available=1 AND p.valid_from_utc<=:now
 AND (p.valid_until_utc IS NULL OR p.valid_until_utc>:now)'''


def catalog():
    return tuple(dict(r) for r in execute(PRICE_SQL+' ORDER BY p.billing_price_id',
        dict(code=PRODUCT,now=utc_now())).mappings().all())


def stage_checkout(user_id, price_id):
    if type(user_id) is not int or user_id<=0 or type(price_id) is not int or price_id<=0:
        raise ValueError('Invalid checkout identifier.')
    if current_app.config.get('STUDYWISE_SANDBOX_BILLING') is not True:
        raise PermissionError('Sandbox billing is disabled.')
    lock_student(user_id)
    now=utc_now()
    params=dict(code=PRODUCT,now=now,pid=price_id,uid=user_id,provider=PROVIDER)
    price=execute(PRICE_SQL+' AND p.billing_price_id=:pid FOR UPDATE',params).mappings().one_or_none()
    if price is None:
        raise ValueError('Price unavailable.')
    execute("""UPDATE checkout_sessions SET checkout_status='EXPIRED'
      WHERE user_id=:uid AND provider_name=:provider AND checkout_status='PENDING'
      AND expires_at_utc<=:now""",params)
    old=execute("""SELECT checkout_id FROM checkout_sessions WHERE user_id=:uid
      AND billing_price_id=:pid AND provider_name=:provider AND checkout_status='PENDING'
      AND expires_at_utc>:now ORDER BY checkout_id LIMIT 1 FOR UPDATE""",params).scalar_one_or_none()
    if old is not None:
        return old
    return execute("""INSERT INTO checkout_sessions (user_id,billing_price_id,provider_name,
      checkout_status,created_at_utc,expires_at_utc) VALUES
      (:uid,:pid,:provider,'PENDING',:now,:expires)""",
      dict(params,expires=now+timedelta(minutes=30))).lastrowid


def owned_checkout(user_id, checkout_id):
    row=execute('''SELECT c.checkout_id,c.checkout_status,c.expires_at_utc,
        p.amount_minor_units,p.currency_code,p.billing_interval FROM checkout_sessions c
        JOIN billing_prices p ON p.billing_price_id=c.billing_price_id
        WHERE c.user_id=:uid AND c.checkout_id=:cid AND c.provider_name=:provider''',
        dict(uid=user_id,cid=checkout_id,provider=PROVIDER)).mappings().one_or_none()
    return None if row is None else dict(row)
