"""Authenticated sandbox billing UI. No browser-supplied payment events."""
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from app.extensions import db
from app.routes.planning import planning_access_required
from app.services.billing_checkout_service import catalog, stage_checkout, owned_checkout, PROVIDER, PRODUCT
from app.services.recommendation_access_service import check_recommendation_access
from app.services.planning_period_service import lock_student
from app.services.schedule_persistence_service import execute, utc_now
from app.services.billing_demo_service import local_gateway_enabled, stage_demo_payment
from app.services.billing_lifecycle_service import stage_expiry
from app.services.onboarding_service import CONSENT_EXPLANATION_VERSION
from app.models.personalization_consent import PersonalizationConsent

billing_bp = Blueprint('billing', __name__, url_prefix='/billing')


def sandbox_enabled():
    return current_app.config.get('STUDYWISE_SANDBOX_BILLING') is True


def money(amount, currency):
    if currency in ('LKR', 'USD', 'EUR', 'GBP', 'AUD', 'CAD', 'INR'):
        return f'{currency} {amount // 100:,}.{amount % 100:02d}'
    return f'{currency} {amount:,} minor units'


def owned_history(uid):
    params = dict(uid=uid, provider=PROVIDER, code=PRODUCT)
    payments = execute("""SELECT t.payment_id,t.amount_minor_units,t.currency_code,t.payment_status,t.paid_at_utc
      FROM payment_transactions t LEFT JOIN checkout_sessions c ON c.checkout_id=t.checkout_id
      LEFT JOIN subscriptions s ON s.subscription_id=t.subscription_id
      WHERE t.provider_name=:provider AND ((t.subscription_id IS NULL AND c.user_id=:uid)
      OR (t.checkout_id IS NULL AND s.user_id=:uid)) ORDER BY t.payment_id DESC LIMIT 100""", params).mappings().all()
    subscriptions = execute("""SELECT s.subscription_id,s.subscription_status,s.cancel_at_period_end,p.billing_interval,
      (SELECT MAX(b.end_at_utc) FROM subscription_billing_periods b WHERE b.subscription_id=s.subscription_id AND b.period_state='PAID') AS paid_until
      FROM subscriptions s JOIN billing_prices p ON p.billing_price_id=s.billing_price_id
      JOIN billing_products bp ON bp.billing_product_id=p.billing_product_id
      WHERE s.user_id=:uid AND s.provider_name=:provider AND bp.product_code=:code ORDER BY s.subscription_id DESC LIMIT 100""",params).mappings().all()
    return tuple(dict(r) for r in payments), tuple(dict(r) for r in subscriptions)


@billing_bp.get('/')
@planning_access_required
def index():
    uid = g.current_user.user_id
    try:
        prices = catalog()
        payments, subscriptions = owned_history(uid)
        decision = check_recommendation_access(uid)
    finally:
        db.session.rollback()
    return render_template('billing/index.html', prices=prices, payments=payments, subscriptions=subscriptions,
        decision=decision, enabled=sandbox_enabled(), demo_enabled=local_gateway_enabled(), money=money,
        active_subscription=any(s['subscription_status'] == 'ACTIVE' and s.get('paid_until') is not None
                                and s['paid_until'] > utc_now() for s in subscriptions))


@billing_bp.post('/checkout')
@planning_access_required
def checkout():
    uid = g.current_user.user_id
    if not sandbox_enabled(): abort(403)
    try:
        # Only the explicitly enabled local demo reconciles expired subscriptions here.
        if local_gateway_enabled():
            stage_expiry(uid)
        cid = stage_checkout(uid, int(request.form.get('price_id', '')))
        db.session.commit()
    except PermissionError:
        db.session.rollback(); abort(403)
    except (ValueError, LookupError):
        db.session.rollback(); abort(400)
    except Exception:
        db.session.rollback(); raise
    return redirect(url_for('billing.checkout_detail', checkout_id=cid), code=303)


@billing_bp.get('/checkout/<int:checkout_id>')
@planning_access_required
def checkout_detail(checkout_id):
    try:
        row = owned_checkout(g.current_user.user_id, checkout_id)
        now = utc_now()
    finally:
        db.session.rollback()
    if row is None: abort(404)
    status = row['checkout_status']
    if status == 'PENDING' and row['expires_at_utc'] <= now: status = 'EXPIRED'
    return render_template('billing/checkout.html', row=row, status=status, money=money, demo_enabled=local_gateway_enabled())


def stage_student_cancellation(uid, sid):
    # Local sandbox instruction, not a fabricated provider notification.
    if not sandbox_enabled(): raise PermissionError('Sandbox disabled.')
    lock_student(uid)
    params = dict(uid=uid, sid=sid, provider=PROVIDER, code=PRODUCT, now=utc_now())
    row = execute("""SELECT s.subscription_status,s.cancel_at_period_end FROM subscriptions s
      JOIN billing_prices p ON p.billing_price_id=s.billing_price_id JOIN billing_products b ON b.billing_product_id=p.billing_product_id
      WHERE s.user_id=:uid AND s.subscription_id=:sid AND s.provider_name=:provider AND b.product_code=:code FOR UPDATE""",params).mappings().one_or_none()
    if row is None: raise LookupError('Subscription not found.')
    if row['subscription_status'] != 'ACTIVE': raise ValueError('Subscription not active.')
    if not row['cancel_at_period_end']:
        execute("""UPDATE subscriptions SET cancel_at_period_end=1,canceled_at_utc=COALESCE(canceled_at_utc,:now)
          WHERE subscription_id=:sid AND user_id=:uid AND provider_name=:provider""",params)


@billing_bp.post('/subscriptions/<int:subscription_id>/cancel')
@planning_access_required
def cancel(subscription_id):
    uid = g.current_user.user_id
    if not sandbox_enabled(): abort(403)
    if request.form.get('confirmed') != 'yes': abort(400)
    try:
        stage_student_cancellation(uid, subscription_id)
        db.session.commit()
    except PermissionError:
        db.session.rollback(); abort(403)
    except LookupError:
        db.session.rollback(); abort(404)
    except ValueError:
        db.session.rollback(); abort(409)
    except Exception:
        db.session.rollback(); raise
    flash('Sandbox renewal canceled. Verified access remains subject to the paid period.', 'success')
    return redirect(url_for('billing.index'), code=303)


@billing_bp.post('/checkout/<int:checkout_id>/demo')
@planning_access_required
def demo_payment(checkout_id):
    if not local_gateway_enabled(): abort(403)
    outcome = request.form.get('outcome')
    if outcome not in ('success', 'decline') or request.form.get('confirmed') != 'yes': abort(400)
    uid = g.current_user.user_id
    try:
        if outcome == 'decline':
            row = owned_checkout(uid, checkout_id)
            if row is None: abort(404)
            # An intentionally declined demonstration has no settlement event.
            db.session.rollback()
            flash('Test payment declined. No payment or entitlement was created.', 'error')
        else:
            created = stage_demo_payment(uid, checkout_id)
            db.session.commit()
            flash('Sandbox payment recorded. Review your access and consent.' if created else 'This checkout was already completed.', 'success')
    except PermissionError:
        db.session.rollback(); abort(403)
    except LookupError:
        db.session.rollback(); abort(404)
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), 'error')
    except Exception:
        db.session.rollback(); raise
    return redirect(url_for('billing.checkout_detail', checkout_id=checkout_id), code=303)


@billing_bp.post('/consent')
@planning_access_required
def consent():
    choice = request.form.get('consent_granted')
    if choice not in ('yes', 'no'): abort(400)
    uid = g.current_user.user_id
    try:
        lock_student(uid)
        db.session.add(PersonalizationConsent(user_id=uid,
            consent_granted=(choice == 'yes'),
            explanation_version=CONSENT_EXPLANATION_VERSION,
            decided_at_utc=utc_now()))
        db.session.commit()
    except ValueError:
        db.session.rollback(); abort(403)
    except Exception:
        db.session.rollback(); raise
    flash('Personalisation consent updated. Your free workspace is unchanged.', 'success')
    return redirect(url_for('billing.index', _anchor='sw-consent'), code=303)
