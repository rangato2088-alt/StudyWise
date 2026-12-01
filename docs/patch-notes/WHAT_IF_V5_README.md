# StudyWise What-if Simulator V5 — simulation only

## Install
Stop the Flask server. Back up app and tests. Extract this ZIP into the StudyWise root (the folder containing app, tests and run.py), replacing the included files. Do not delete other files. No schema changes, database migration or new dependency is needed. Based on the previous V4 simulator, shared navigation and duration-input patches in this project.

## Behaviour
1. Choose the planning period and create or open a scenario.
2. Open one of five input panels: scheduling percentage (70/80/90/100), add/remove future availability, remaining workload, hypothetical task, or missed future session. Save each adjustment; the summary shows how many are saved. A no-change run is also allowed for comparison.
3. Run simulation. Before = recalculation using original academic inputs; After = recalculation using hypothetical changes. The original approved calendar snapshot is shown separately. Saved comparisons show their snapshot date, current/stale status, time/capacity, deadline warnings including unresolved, calendar changes and task-level suggested actions. Changes to reserve are projections, not ledger transactions.
4. Review, edit/run again, or discard a scenario. The simulator cannot update real academic inputs, availability, approved calendar versions, study history or reserve ledger. Scenario inputs and comparison records are saved in existing scenario/proposal tables.

## Security boundary
The old POST /what-if/preview/<id>/apply is denied with 403 (valid CSRF and authentication required by the application; missing CSRF remains 400). Existing ordinary calendar approval guards also reject WHAT_IF proposals. No apply or approval control appears in the ordinary simulator. Previous applied snapshots remain historical; no past approvals are reversed. The premium recommendation review uses a separate GET /recommendations/preview/<id> and POST /recommendations/preview/<id>/approve. The server verifies entitlement, ownership, recommendation binding and explicit approval, and calls the existing recommendation service. Ordinary simulator proposals cannot pass that gate. The former simulator-confirmed postponement workflow is no longer exposed from the simulator. Use ordinary planning/recovery to make real changes. Internal approval services remain for existing recommendation code and its tests; they are not exposed by the ordinary simulator.

## Validation
Existing server validation remains authoritative: permitted allocation values, owned unfinished tasks, positive integer minutes, valid task types/subject/ratings, future non-overlapping availability within the period, unlocked unused future study blocks, locked session protection, dependencies, stale inputs and pending study activity. Client controls provide local date boundaries, time ordering and split hour/minute entry. Errors return to the input panel. Saved data is escaped via Jinja. The simulation engine retains its original scheduling algorithms.

## Tests (PowerShell)
```
.\.venv\Scripts\python.exe -m pytest tests/test_what_if_read_only_examples.py tests/browser/test_what_if_ui_v4.py tests/browser/test_ui_simulator_workspace.py -q -x
.\.venv\Scripts\python.exe -m pytest tests/browser/test_what_if_interface.py tests/browser/test_what_if_apply_interface.py tests/browser/test_what_if_comparison.py tests/browser/test_what_if_persistence.py -q -x
.\.venv\Scripts\python.exe -m pytest tests -q -x
.\.venv\Scripts\python.exe run.py
```
31 isolated pure-engine and template tests passed in the preparation environment (database-only dependencies were blocked). 18 isolated Chromium layout/theme combinations and interaction checks passed using rendered templates with local assets inlined. Flask/MySQL and live authentication, CSRF, persistence, recommendation approval, and complete regression suite require your local environment. The browser tests for the obsolete apply behaviour have been replaced with direct denial and unchanged real-data assertions. No tests were skipped to claim a successful full suite. Preview screenshots are produced from synthetic inputs; actual calculation used the StudyWise scheduling engine, not your live database.
