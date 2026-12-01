# StudyWise Start Page & Authentication UI

Install by extracting at the StudyWise project root after backing up `app` and `tests`.
The only Python application file changed is `app/__init__.py` (the root route returns `start.html`). It is based on the supplied source snapshot. If you edited the app factory after that snapshot, merge only the `home()` return change rather than overwriting it.

- `/`: public landing, no popup initially.
- `/auth/login`, `/auth/register`: compatible direct entry and server validation failure pages, with the selected form open. Switching from a direct auth URL uses the corresponding existing route; switching on `/` stays on the page.
- Login/register POST, verification, password reset, session and onboarding routes are unchanged. Sign out retains the existing redirect, with the landing page showing the signed-out notice rather than opening a modal.
- Forms have real CSRF tokens; JavaScript never authenticates, stores credentials or displays fake success.
- Logo assets are reused from the prior branding patch. Marketing content and illustrative schedule are in `app/templates/start.html`; colours and layout in `app/static/css/start_page.css`; dialog behaviour in `app/static/js/start_page.js`.
- Static assets are local. No new dependency. No database migration. Existing authenticated workspace UI is unchanged.
- Test locally with `.\.venv\Scripts\python.exe -m pytest tests -q -x`, then launch `run.py` or the existing billing demo runner if testing billing.
- Isolated Jinja and Chromium checks do not replace actual Flask/MySQL, OTP delivery and login tests. Browser snapshots are rendered with fixture tokens, not live authentication.
