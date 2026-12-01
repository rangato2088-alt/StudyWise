# StudyWise Premium & Billing V4

## Install (Windows PowerShell)
Stop Flask with Ctrl+C. Work in the StudyWise project root, make a backup of `app` and `tests`, then extract this ZIP into that root. Do not delete existing folders. No schema migration or extra package is needed for the existing StudyWise environment.

Run the existing test suite: `\.venv\Scripts\python.exe -m pytest tests -q -x` (in PowerShell use ` .\.venv\Scripts\python.exe ... `).

## Local coursework demonstration (not for public deployment)
Use a **development/test database and a test account only**. The following command uses the existing database configuration, enables the sandbox on localhost, and explicitly seeds example prices only if no price versions are configured. It does not overwrite existing prices. It refuses to seed if historic prices exist but none are available.

```powershell
.\.venv\Scripts\python.exe run_billing_demo.py --seed-demo-prices
```

Open http://127.0.0.1:5000/recommendations/ and sign in with your test student. Choose Explore premium plans, grant consent separately if desired, select a price, and confirm the simulated payment. No real card or personal banking details are requested. The server signs a simulated provider event and calls the existing settlement service; the browser cannot set a paid entitlement or submit a payment amount. The checkout page indicates completion after the transaction commits. Test a declined payment before a successful one; the declined demo does not create a payment record or entitlement. Check payment history, paid period, and recommendation access. Refresh or resubmit the same completed checkout to confirm no duplicate charge. Test withdrawal of consent and cancellation-at-period-end. Cancellation keeps verified access for the paid period; it does not refund it. Recommendation generation still depends on actual verified history, an active planning period and type-specific evidence. Free features are unaffected.

To start the demo subsequently, omit `--seed-demo-prices`. To run the normal system, use `run.py` as before. The local simulator is off unless explicitly configured. Sandbox prices/transactions/consent/entitlements persist in the configured database; stopping the demo does not erase them. Do not use a production database, deploy the demo runner publicly, or use real card data. No automatic renewal scheduler, external payment gateway, student discount codes, Apple/Google Pay, LankaQR or self-service refund flow is added by this update. Existing backend verified event services remain available. Real payment integration requires a chosen provider and merchant configuration.

## Sample catalog (only when explicitly seeded)
USD 9.99 monthly / 89.90 annually; LKR 2,990 monthly / 26,880 annually. These are coursework sample prices from the supplied reference, not live commercial prices. Annual amounts are total yearly charges. Existing database prices always take precedence.

## Validation
20 existing template tests and 16 isolated Chromium layout/interaction checks passed. New local-gateway security regression tests are included but require the existing Flask dependencies; run the full suite on your machine. Live MySQL settlement, subscription and recommendation generation remain to be tested. No claim of error-free production readiness.
