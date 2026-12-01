# StudyWise

Intelligent student calendar and academic workload optimization tool (NIBM HNDSE PDSA coursework). The Flask application uses MySQL and custom Max Heap, AVL Tree and directed Graph implementations.

## Local setup (Windows PowerShell)

Use Python 3.14 (the supplied development environment reports 3.14.10) and MySQL 8.0.16 or later. Open the folder containing `run.py` in VS Code.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` locally: supply the database connection fields, SMTP settings for email verification, a random `SECRET_KEY`, and a separate hexadecimal `OTP_SECRET_KEY`. Generate each key independently with `python -c "import secrets; print(secrets.token_hex(32))"`. Do not publish `.env`.

### Database

Use a fresh local MySQL database. In MySQL Workbench execute `database/schema.sql` only for a fresh installation; it selects `studywise_3nf_final` explicitly. Set `DB_NAME` to that database. This schema already contains migration 020 and 021 structures. It still declares `schedule_proposals.summary` as TEXT: apply the retained migration `migrations/what_if_summary_mediumtext.sql` to the correct database or run the checked migration below. Do not re-import the full schema over an existing installation. Back up existing data before any migration.

```powershell
.\.venv\Scripts\python.exe migrate_what_if_summary.py
.\.venv\Scripts\python.exe run.py
```

Open http://127.0.0.1:5000/ and check http://127.0.0.1:5000/health for database connectivity. The development server runs in debug mode; do not expose it publicly. Billing is a sandbox/demo, not a live payment integration.

## Testing

Tests use the database configured in `.env`; `TESTING=True` does not select a separate database. Before running any tests, configure a disposable MySQL database/instance with the schema and required migration, and use test SMTP settings only. To use a different database name, edit a COPY of the schema's CREATE DATABASE and USE statements first. Never run integration tests against personal or production data.

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest tests -q
```

The dependency pins are preserved from the supplied environment, with missing browser-test packages restored; availability on package indexes and full installation have not been verified here.

## Repository layout

- `app/`: algorithms, services, models, routes, templates and static assets.
- `database/`, `migrations/`: fresh schema and incremental changes.
- `tests/`: unit, integration and browser tests.
- `artifacts/performance/`: historical benchmark CSVs; rerun to obtain current measurements.
- `docs/`: complexity notes and historical patch notes (not installation instructions for this assembled version).

The source is an assembled existing project. Record actual authorship and subsequent contributions in Git; do not attribute imported code to someone who did not write it.
