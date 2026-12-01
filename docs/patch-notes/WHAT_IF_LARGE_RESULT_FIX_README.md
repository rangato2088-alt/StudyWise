# StudyWise What-if V5.1 — Large Result Storage Fix

Install over V5. The old persistence service rejected a result above 65,535 bytes, matching the MySQL TEXT column limit. A comparison stores the baseline, simulated calendar, approved future blocks, task risks and placement changes, so a single allocation change can exceed that limit.

This patch preserves the existing JSON structure and all comparison rows. It raises the application safety ceiling to 4 MiB, checks actual column capacity and MySQL connection packet size for large results, and includes an explicit TEXT-to-MEDIUMTEXT migration. The migration preserves the existing data and is repeatable. No approved calendar, academic task, availability, allocation, reserve ledger or schedule-generation algorithm is changed. The V5 simulation-only restriction remains unchanged. Premium recommendation logic is not modified.

## Install (Windows PowerShell, from the project root)
1. Stop the Flask server. Back up app/tests and export your existing MySQL database using MySQL Workbench Data Export before altering its schema.
2. Extract this ZIP over the project root. Do not re-import the full original schema into an existing database.
3. Run `.\.venv\Scripts\python.exe migrate_what_if_summary.py`. Confirm the printed database is the intended StudyWise database and the script reports storage ready. If your DB user has no ALTER permission, have the database administrator run the SQL migration against the correct database.
4. Run `.\.venv\Scripts\python.exe -m pytest tests/test_what_if_large_preview_storage.py tests/browser/test_what_if_large_preview_database.py tests/browser/test_what_if_persistence.py -q -x`. Use the appropriate test database; apply the migration there too if separate from the normal database.
5. Run the full regression suite: `.\.venv\Scripts\python.exe -m pytest tests -q -x`.
6. Start server: `.\.venv\Scripts\python.exe run.py`. Open `/what-if/`, reopen the saved draft, click Run simulation. No need to recreate your scenario. Check the Review results and comparison calendars.

For fresh database installations, apply the SQL migration after creating the original schema. Do not run it before creating the tables.

## Checks
Six new storage unit tests passed locally with the database and other service dependencies mocked, using the actual patched serialization and save functions. One additional MySQL integration test is provided but was not run locally. It uses synthetic calendar rows to reproduce a result over the old limit and checks real persisted round-trip and calendar-state isolation. Live MySQL, the actual scheduling engine on your data, browser flow and full regression testing remain pending. Very large results above 4 MiB or the configured packet limit still report an explicit error. No calendar blocks are silently dropped.
