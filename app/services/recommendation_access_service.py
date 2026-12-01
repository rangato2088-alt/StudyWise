"""Internal paid-access gate; readiness is evaluated separately.
Use authenticated owner ID only. Caller owns transaction and must recheck
on every request; do not cache positive decisions across requests.
"""
from app.services.schedule_persistence_service import execute, utc_now
from app.services.recommendation_history_service import collect_verified_history


def check_recommendation_access(user_id):
    if type(user_id) is not int or user_id <= 0:
        raise ValueError("Invalid student identifier.")
    params = {"uid": user_id, "now": utc_now()}
    consent = execute("""SELECT c.consent_id, c.consent_granted
        FROM personalization_consents c JOIN users u ON u.user_id=c.user_id
        WHERE u.user_id=:uid AND u.account_status='ACTIVE'
          AND c.decided_at_utc<=:now
        ORDER BY c.decided_at_utc DESC,c.consent_id DESC LIMIT 1
        """, params).mappings().one_or_none()
    if consent is None or consent['consent_granted'] != 1:
        return {'allowed':False,'decision_code':'NO_CONSENT',
                'consent_id':None if consent is None else consent['consent_id'],
                'entitlement_id':None}
    grant = execute("""SELECT e.entitlement_id FROM paid_entitlements e
        JOIN users u ON u.user_id=:uid AND u.account_status='ACTIVE'
        LEFT JOIN subscriptions s ON s.subscription_id=e.subscription_id
        LEFT JOIN payment_transactions p ON p.payment_id=e.one_time_payment_id
        LEFT JOIN checkout_sessions c ON c.checkout_id=p.checkout_id
        WHERE e.entitlement_code='PERSONALIZED_RECOMMENDATIONS'
          AND e.entitlement_status='ACTIVE' AND e.starts_at_utc<=:now
          AND (e.ends_at_utc IS NULL OR e.ends_at_utc>:now)
          AND ((e.one_time_payment_id IS NULL AND s.user_id=:uid
                AND s.subscription_status='ACTIVE'
                AND EXISTS (SELECT 1 FROM subscription_billing_periods b
                    JOIN payment_transactions bp ON bp.payment_id=b.payment_id
                    WHERE b.subscription_id=s.subscription_id
                      AND bp.subscription_id=s.subscription_id
                      AND bp.payment_status='SUCCEEDED' AND bp.paid_at_utc<=:now
                      AND b.period_state='PAID' AND b.start_at_utc<=:now
                      AND b.end_at_utc>:now))
               OR (e.subscription_id IS NULL AND c.user_id=:uid
                   AND c.checkout_status='COMPLETED'
                   AND p.payment_status='SUCCEEDED' AND p.paid_at_utc<=:now))
          AND EXISTS (SELECT 1 FROM entitlement_provider_events ep
              JOIN payment_provider_events pe ON pe.provider_event_id=ep.provider_event_id
              WHERE ep.entitlement_id=e.entitlement_id
                AND ep.effect_kind IN ('ACTIVATE','EXTEND')
                AND pe.signature_verified=1 AND pe.processing_state='APPLIED'
                AND pe.processed_at_utc<=:now AND ep.recorded_at_utc<=:now
                AND pe.provider_name=COALESCE(s.provider_name,p.provider_name))
        ORDER BY e.entitlement_id LIMIT 1
        """, params).mappings().one_or_none()
    return {'allowed':grant is not None,
            'decision_code':'ALLOWED' if grant is not None else 'NO_ENTITLEMENT',
            'consent_id':consent['consent_id'],
            'entitlement_id':None if grant is None else grant['entitlement_id']}


def collect_authorized_history(user_id):
    """Internal two-gate result, NOT permission to generate recommendations.
    Global and type-specific readiness must still pass (Step 21.4).
    """
    decision = check_recommendation_access(user_id)
    if not decision['allowed']:
        raise PermissionError(decision['decision_code'])
    return {'access':decision,'history':collect_verified_history(user_id)}
