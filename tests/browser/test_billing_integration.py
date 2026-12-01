"""Cross-service MySQL integration tests; billing fixture rolls back all writes."""
from datetime import timedelta
import pytest
from test_billing_lifecycle import (app, students, browser_student, billing, signed,
    recurring, settlement, refund_args)
from app.services.billing_one_time_service import stage_one_time_payment
from app.services.billing_subscription_service import stage_subscription_payment
from app.services.billing_lifecycle_service import stage_full_refund, stage_expiry
from app.services.recommendation_access_service import check_recommendation_access
from app.services.billing_checkout_service import owned_checkout
from app.services.schedule_persistence_service import execute, utc_now
from app.routes.billing import owned_history, stage_student_cancellation


def consent(uid, granted=1):
    execute('INSERT INTO personalization_consents (user_id,consent_granted,explanation_version,decided_at_utc) VALUES (:u,:g,\'test\',:n)',dict(u=uid,g=granted,n=utc_now()))


def test_pending_not_paid(settlement):
    e,_,_=settlement; uid=e['user_id']; consent(uid)
    assert owned_checkout(uid,e['checkout_id'])['checkout_status']=='PENDING'
    assert check_recommendation_access(uid)['decision_code']=='NO_ENTITLEMENT'


def test_one_time_unlock(settlement):
    e,args,_=settlement; uid=e['user_id']; consent(uid)
    grant=stage_one_time_payment(*args())
    assert check_recommendation_access(uid)['entitlement_id']==grant
    payments,subscriptions=owned_history(uid)
    assert len(payments)==1 and payments[0]['payment_status']=='SUCCEEDED'
    assert not subscriptions
    assert owned_history(0)==((),())


def test_consent_required(settlement):
    e,args,_=settlement; uid=e['user_id']; consent(uid,0)
    stage_one_time_payment(*args())
    assert check_recommendation_access(uid)['decision_code']=='NO_CONSENT'
    consent(uid)
    assert check_recommendation_access(uid)['allowed']
    consent(uid,0)
    assert not check_recommendation_access(uid)['allowed']


def test_refund_blocks_access(settlement,signed):
    e,args,_=settlement; uid=e['user_id']; consent(uid)
    stage_one_time_payment(*args()); assert check_recommendation_access(uid)['allowed']
    stage_full_refund(*refund_args(e,signed))
    assert check_recommendation_access(uid)['decision_code']=='NO_ENTITLEMENT'
    assert owned_history(uid)[0][0]['payment_status']=='REFUNDED'


def test_event_required(settlement):
    e,args,_=settlement; uid=e['user_id']; consent(uid)
    g=stage_one_time_payment(*args()); assert check_recommendation_access(uid)['allowed']
    execute('UPDATE payment_provider_events pe JOIN entitlement_provider_events ep ON ep.provider_event_id=pe.provider_event_id SET pe.signature_verified=0 WHERE ep.entitlement_id=:g',dict(g=g))
    assert not check_recommendation_access(uid)['allowed']


def test_subscription_unlock(recurring):
    e,args,_=recurring; uid=e['user_id']; consent(uid)
    g=stage_subscription_payment(*args())
    assert check_recommendation_access(uid)['entitlement_id']==g
    payments,subscriptions=owned_history(uid)
    assert len(payments)==1 and payments[0]['payment_status']=='SUCCEEDED'
    assert len(subscriptions)==1 and subscriptions[0]['paid_until']>utc_now()


def test_cancel_keeps_paid_access(recurring):
    e,args,renew=recurring; uid=e['user_id']; consent(uid)
    stage_subscription_payment(*args()); sid=owned_history(uid)[1][0]['subscription_id']
    stage_student_cancellation(uid,sid); stage_student_cancellation(uid,sid)
    assert owned_history(uid)[1][0]['cancel_at_period_end']==1
    assert check_recommendation_access(uid)['allowed']
    with pytest.raises(ValueError,match='not renewable'): stage_subscription_payment(*renew())


def test_expiry_gate_before_job(recurring):
    e,args,_=recurring; uid=e['user_id']; consent(uid)
    g=stage_subscription_payment(*args()); now=utc_now()
    p=dict(g=g,ref=e['subscription_ref'],start=now-timedelta(days=32),end=now-timedelta(days=1))
    execute('UPDATE subscription_billing_periods b JOIN subscriptions s ON s.subscription_id=b.subscription_id SET b.start_at_utc=:start,b.end_at_utc=:end WHERE s.provider_subscription_ref=:ref',p)
    execute('UPDATE paid_entitlements SET starts_at_utc=:start,ends_at_utc=:end WHERE entitlement_id=:g',p)
    assert not check_recommendation_access(uid)['allowed']
    assert stage_expiry(uid)==1
    assert not check_recommendation_access(uid)['allowed']


def test_renewal_preserves_access(recurring):
    e,args,renew=recurring; uid=e['user_id']; consent(uid)
    g=stage_subscription_payment(*args()); now=utc_now()
    p=dict(ref=e['subscription_ref'],start=now-timedelta(days=29),end=now+timedelta(hours=1))
    execute('UPDATE subscription_billing_periods b JOIN subscriptions s ON s.subscription_id=b.subscription_id SET b.start_at_utc=:start,b.end_at_utc=:end WHERE s.provider_subscription_ref=:ref',p)
    a=renew(); assert stage_subscription_payment(*a)==g
    assert stage_subscription_payment(*a)==g
    assert check_recommendation_access(uid)['entitlement_id']==g
    assert len(owned_history(uid)[0])==2


def test_subscription_refund_blocks_access(recurring,signed):
    e,args,_=recurring; uid=e['user_id']; consent(uid)
    stage_subscription_payment(*args()); assert check_recommendation_access(uid)['allowed']
    stage_full_refund(*refund_args(e,signed))
    assert not check_recommendation_access(uid)['allowed']
    assert owned_history(uid)[1][0]['subscription_status']=='CANCELED'
