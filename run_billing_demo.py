"""Explicit local coursework sandbox. Never deploy this runner publicly."""
import argparse
import secrets
from app import create_app
from app.extensions import db
from app.services.billing_checkout_service import catalog, PRODUCT
from app.services.schedule_persistence_service import execute, utc_now


def seed_demo_prices():
    # Only seed an empty product catalog; never overwrite existing price versions.
    if catalog():
        print('Existing available prices retained.'); return
    params = dict(code=PRODUCT, now=utc_now())
    row = execute('SELECT billing_product_id FROM billing_products WHERE product_code=:code FOR UPDATE', params).scalar_one_or_none()
    if row is None:
        row = execute("INSERT INTO billing_products (product_code,title,description,is_enabled) VALUES (:code,'Premium intelligence','Local coursework sandbox',1)", params).lastrowid
    else:
        # Existing product may intentionally be disabled or contain historic prices.
        existing = execute('SELECT COUNT(*) FROM billing_prices WHERE billing_product_id=:pid', {'pid':row}).scalar()
        if existing:
            raise ValueError('Existing price versions found. Ask the administrator to configure the catalog; no changes made.')
        execute('UPDATE billing_products SET is_enabled=1 WHERE billing_product_id=:pid', {'pid':row})
    for currency, interval, amount in [('USD','MONTHLY',999),('USD','YEARLY',8990),('LKR','MONTHLY',299000),('LKR','YEARLY',2688000)]:
        execute('''INSERT INTO billing_prices (billing_product_id,amount_minor_units,currency_code,billing_interval,valid_from_utc,is_available)
            VALUES (:pid,:amount,:currency,:interval,:now,1)''', dict(pid=row, amount=amount, currency=currency, interval=interval, now=params['now']))
    print('Demo catalog created (USD/LKR monthly and annual). No real charges.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed-demo-prices',action='store_true',help='Explicitly insert sample prices only into an empty catalog.')
    args=parser.parse_args()
    app=create_app()
    app.config.update(STUDYWISE_SANDBOX_BILLING=True, STUDYWISE_LOCAL_PAYMENT_DEMO=True,
                      STUDYWISE_SANDBOX_WEBHOOK_SECRET=secrets.token_hex(32))
    if args.seed_demo_prices:
        with app.app_context():
            try:
                seed_demo_prices(); db.session.commit()
            except Exception:
                db.session.rollback(); raise
    print('LOCAL SANDBOX ONLY — no real money, cards or external provider.')
    app.run(host='127.0.0.1', port=5000, debug=False, use_reloader=False)

if __name__=='__main__': main()
