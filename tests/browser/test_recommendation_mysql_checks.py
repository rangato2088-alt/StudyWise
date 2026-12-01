"""Real MySQL checks using disposable browser students and rolled-back test rows."""
from datetime import timedelta
from uuid import uuid4
import pytest
from test_what_if_scenario_management import app, students, browser_student
from app.extensions import db
from app.services.schedule_persistence_service import execute, utc_now
from app.services.recommendation_access_service import check_recommendation_access
from app.services.recommendation_history_service import collect_verified_history
from app.services.recommendation_batch_service import pending_ids
from app.services.task_postponement_service import collect_postponement_evidence


@pytest.fixture
def evidence(browser_student):
    uid = browser_student['user_id']
    db.session.rollback()
    now = utc_now() - timedelta(seconds=1)
    try:
        execute("INSERT INTO personalization_consents (user_id,consent_granted,explanation_version,decided_at_utc) VALUES (:u,1,'test',:n)", {'u':uid,'n':utc_now()})
        yield uid, now
    finally:
        db.session.rollback()


def paid(uid, now):
    # Synthetic payment records exist only in this uncommitted test transaction.
    p = {'u':uid,'n':now,'ref':uuid4().hex}
    product = execute("INSERT INTO billing_products (product_code,title) VALUES (:ref,'Integration test')", p).lastrowid
    price = execute("INSERT INTO billing_prices (billing_product_id,amount_minor_units,currency_code,billing_interval,valid_from_utc) VALUES (:id,100,'LKR','ONE_TIME',:n)", dict(p,id=product)).lastrowid
    checkout = execute("INSERT INTO checkout_sessions (user_id,billing_price_id,provider_name,checkout_status) VALUES (:u,:id,'TEST_ONLY','COMPLETED')", dict(p,id=price)).lastrowid
    payment = execute("INSERT INTO payment_transactions (checkout_id,provider_name,amount_minor_units,currency_code,payment_status,paid_at_utc) VALUES (:id,'TEST_ONLY',100,'LKR','SUCCEEDED',:n)", dict(p,id=checkout)).lastrowid
    entitlement = execute("INSERT INTO paid_entitlements (one_time_payment_id,entitlement_status,starts_at_utc) VALUES (:id,'ACTIVE',:n)", dict(p,id=payment)).lastrowid
    event = execute("INSERT INTO payment_provider_events (provider_name,external_event_ref,event_type,signature_verified,processed_at_utc,processing_state) VALUES ('TEST_ONLY',:ref,'TEST',1,:n,'APPLIED')", p).lastrowid
    execute("INSERT INTO entitlement_provider_events (entitlement_id,provider_event_id,effect_kind,recorded_at_utc) VALUES (:e,:v,'ACTIVATE',:n)", dict(p,e=entitlement,v=event))
    return entitlement,event,payment


def test_real_history(evidence):
    uid,_ = evidence
    h = collect_verified_history(uid)
    assert h['user_id'] == uid
    assert h['tasks'] and h['verified_session_count'] == 0
    assert h['timezone_name'] == 'UTC'


def test_real_no_payment(evidence):
    uid,_ = evidence
    assert check_recommendation_access(uid)['decision_code'] == 'NO_ENTITLEMENT'


def test_real_paid_and_revoked(evidence):
    uid,now = evidence
    entitlement,event,payment = paid(uid,now)
    assert check_recommendation_access(uid)['entitlement_id'] == entitlement
    execute("UPDATE payment_provider_events SET signature_verified=0 WHERE provider_event_id=:id", {'id':event})
    assert not check_recommendation_access(uid)['allowed']
    execute("UPDATE payment_provider_events SET signature_verified=1 WHERE provider_event_id=:id", {'id':event})
    execute("UPDATE payment_transactions SET payment_status='REFUNDED' WHERE payment_id=:id", {'id':payment})
    assert not check_recommendation_access(uid)['allowed']


def test_real_consent_revocation(evidence):
    uid,now = evidence
    paid(uid,now)
    assert check_recommendation_access(uid)['allowed']
    execute("INSERT INTO personalization_consents (user_id,consent_granted,explanation_version,decided_at_utc) VALUES (:u,0,'test',:n)", {'u':uid,'n':utc_now()})
    assert check_recommendation_access(uid)['decision_code'] == 'NO_CONSENT'


def test_real_empty_queries(evidence):
    uid,_ = evidence
    assert pending_ids(uid) == ()
    assert collect_postponement_evidence(uid) == ()
