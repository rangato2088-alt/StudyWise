"""Local-only simulated gateway; never use for real payment processing.

The browser supplies only the owned checkout ID and a confirmation. Amounts,
identity, event references and signature are derived on the server. The normal
verified settlement pipeline remains the only writer of paid entitlements.
"""
import hashlib
import hmac
import json
from datetime import timezone
from flask import current_app, request
from app.services.billing_checkout_service import owned_checkout
from app.services.billing_subscription_service import stage_subscription_payment
from app.services.billing_one_time_service import stage_one_time_payment
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import utc_now


def local_gateway_enabled():
    config = current_app.config
    secret = config.get('STUDYWISE_SANDBOX_WEBHOOK_SECRET')
    return (config.get('STUDYWISE_SANDBOX_BILLING') is True
            and config.get('STUDYWISE_LOCAL_PAYMENT_DEMO') is True
            and isinstance(secret, str) and len(secret.encode()) >= 32
            and request.remote_addr in ('127.0.0.1', '::1')
            and request.host.split(':')[0] in ('127.0.0.1', 'localhost'))


def stage_demo_payment(uid, checkout_id):
    if not local_gateway_enabled():
        raise PermissionError('Local payment demo is disabled.')
    # Serialize even the initial read with the existing account lock.
    lock_student(uid)
    row = owned_checkout(uid, checkout_id)
    if row is None:
        raise LookupError('Checkout not found.')
    if row['checkout_status'] == 'COMPLETED':
        return False  # A refresh or duplicate submit cannot charge again.
    now = utc_now()
    if row['checkout_status'] != 'PENDING' or row['expires_at_utc'] <= now:
        raise ValueError('Checkout has expired or is no longer payable.')
    ref = f'local-demo-{uid}-{checkout_id}'
    event = dict(id=ref, user_id=uid, checkout_id=checkout_id,
                 amount_minor_units=row['amount_minor_units'],
                 currency_code=row['currency_code'], payment_ref=ref+'-payment')
    if row['billing_interval'] in ('MONTHLY', 'YEARLY'):
        event.update(type='subscription.started', period_number=1,
                     subscription_ref=ref+'-subscription')
        settle = stage_subscription_payment
    elif row['billing_interval'] == 'ONE_TIME':
        event['type'] = 'payment.succeeded'
        settle = stage_one_time_payment
    else:
        raise ValueError('Unsupported billing interval.')
    raw = json.dumps(event, sort_keys=True, separators=(',', ':')).encode()
    timestamp = str(int(now.replace(tzinfo=timezone.utc).timestamp()))
    secret = current_app.config['STUDYWISE_SANDBOX_WEBHOOK_SECRET'].encode()
    signature = hmac.new(secret, timestamp.encode()+b'.'+raw, hashlib.sha256).hexdigest()
    settle(raw, timestamp, signature)
    return True
