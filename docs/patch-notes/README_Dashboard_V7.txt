StudyWise Academic Dashboard V7

Install from the StudyWise project root after backing up app and tests. Extract the ZIP over the existing project. No database migrations or new dependencies.

Files: dashboard template, scoped CSS, read-only list filters, dashboard template regression tests. Shared header, logo, navigation, routes, services, schema, timer, reviews and scheduling logic are not modified.

Dashboard data remains server-rendered. Up next shows the first existing upcoming session; Open session calendar goes to the relevant period, while Focus timer opens the existing task-selection/active-timer route. It does not auto-start a session. Search and deadline filters apply only to the five entries supplied by the backend per list. Completed task status is not toggled in the dashboard. Risk and reserve figures are historical values at schedule generation, not current live balances. What-if links to the existing simulation-only workspace.

Test: .\.venv\Scripts\python.exe -m pytest tests/browser/test_ui_dashboard.py -q
Run: .\.venv\Scripts\python.exe run.py
Open: http://127.0.0.1:5000/academic-dashboard/

Validation: 13 template tests passed in isolated Jinja environment; Chromium checked list search, overdue filter, clear/reset, no-match states, light/dark themes and dashboard horizontal overflow at six widths, with synthetic fixtures and local assets inlined due to browser network restrictions. Live Flask/MySQL integration not run here.
