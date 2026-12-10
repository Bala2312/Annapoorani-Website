# Cloud Kitchen Inventory & AI Management System

## Status overview

Implemented:
- Menu, SOP, guest orders, production batches, stock allocation, measured usage/returns/waste/shortage, reconciliation, reports, audit logging, and AI observations
- Startup guards that permit destructive reset only for explicitly opted-in test SQLite, with no automatic demo-data seeding
- Separate liveness and database-readiness endpoints
- Server-configured operational settings, role permissions, and public-order/login/OTP rate limits
- SQLite test suite and a guarded SQLite backup/restore test utility

Not production-ready:
- Public ordering stays disabled in staging/production. Dish prices, taxes, delivery fees, order confirmation and payment workflows are not implemented/configured.
- The public-order and authentication limits are in-memory and per-process; production still needs a distributed edge limit.
- Database backups can be run with the provided command, but scheduling, alerting, and production restore rehearsal depend on the chosen host and a disposable PostgreSQL environment.
- External market-price, SMS, monitoring, payment, and customer-contact integrations are not connected.

## Stack

- Backend: FastAPI, SQLAlchemy 2.x, Pydantic
- Database: PostgreSQL for production; SQLite for testing
- Frontend: HTML, CSS, JavaScript, Bootstrap 5
- ML: pandas, NumPy, scikit-learn, statsmodels, joblib
- Testing: pytest, pytest-asyncio, FastAPI TestClient

## Project structure

- `backend/app` — FastAPI routes, services, DB models, and ML utilities
- `backend/tests` — backend regression tests
- `frontend` — static HTML/CSS/JS screens
- `scripts` — seeding and utility scripts

## Environment variables

Use `.env.example` as a safe local-development template. It contains no production credentials. Deployable environments require PostgreSQL, a unique secret of at least 32 characters, explicit CORS origins, and owner-approved business configuration. `APP_ENV` and `DEPLOYMENT_ENV` must match in staging and production. Test mode requires an explicit SQLite URL ending in `*_test.db` or `*_test.sqlite3`, plus `ALLOW_TEST_DATABASE_RESET=true`.

## Run locally

1. Create a Python virtual environment.
2. Install dependencies:
   `pip install -r requirements.txt`
3. Copy `.env.example` to `.env`. The development example uses a local SQLite database; development startup creates missing tables without dropping existing data or adding sample data.
4. Start the backend from the project root:
   `py -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000`
5. Open `http://127.0.0.1:8000/`. FastAPI serves the public site and the admin pages.

For PostgreSQL development or deployment, set `DATABASE_URL` to the selected PostgreSQL database and apply Alembic migrations before starting the application:

`py -m alembic -c backend\alembic.ini upgrade head`

Migrations were checked by generating PostgreSQL SQL offline; no external or production database was accessed.

### Local ordering and admin access

- Local development creates the bootstrap admin on the first login: username `admin`, password `admin123`.
- These are development-only defaults. Set `DEFAULT_ADMIN_USERNAME` and a strong `DEFAULT_ADMIN_PASSWORD` in `.env` before sharing the development server. Production and staging do not create a default admin; provision an administrator separately.
- Sign in at `/pages/login.html`, then define an inventory-backed SOP for each dish in the SOP page.
- In Orders, select dishes with SOPs and choose **Open service**. Customers can add items and place guest orders from the public Menu and Checkout pages without creating a staff account.
- Choose **Lock Service** to stop new orders. The admin Orders page then shows the SOP-based ingredient pull list, current available stock, recommended use, shortages, and whether predictions use historical/trained ML corrections or the deterministic SOP baseline.
- Local development checkout creates an unconfirmed, uncharged order request. It does not collect payment or imply a final price. Production/staging order submission is disabled.

### Health checks

- `GET /health/live` reports whether the API process is responsive.
- `GET /health/ready` and `GET /api/health/ready` check database connectivity and return HTTP 503 when it is unavailable.

### Database backup

Run the backup command from the project root so relative SQLite `DATABASE_URL` paths resolve the same way as the application. Keep the output directory private and outside source control:

```powershell
$env:PYTHONPATH = "$PWD\backend"
py -m app.ops.database_backup --output-dir "$env:LOCALAPPDATA\AnnapooraniBackups"
```

PostgreSQL backups use `pg_dump` and require that executable on `PATH`. The restore command in the utility is deliberately limited to test-mode SQLite targets inside the operating system temporary directory. A production PostgreSQL restore must be rehearsed against a disposable PostgreSQL database before a host-specific restore runbook is approved.

## API overview

- `GET /api/health`
- `POST /api/auth/login`
- `GET /api/dashboard/summary`
- `GET /api/inventory/stock`
- `POST /api/inventory/purchase`
- `GET /api/sop/dishes`
- `POST /api/sop/dish`
- `GET /api/menu/today`
- `POST /api/orders`
- `POST /api/orders/lock`
- `GET /api/chef-log/pending`
- `POST /api/chef-log/submit`
- `GET /api/reports/eod`
- `GET /api/reports/weekly`
- `GET /api/reports/forecast`
- `GET /api/reports/purchase-recommendations`

## Frontend pages

- Login
- Dashboard
- SOP
- Inventory
- Orders
- Chef Log
- Reports
- Settings

## AI architecture

The project uses a deterministic SOP/BOM baseline and a simple learning layer on top of it. The AI logic persists observations and model health metrics, but it does not replace the configured operational workflow and it does not fabricate predictions without historical data.

## Production notes

- Production database should be PostgreSQL.
- Test execution is intentionally isolated to SQLite for speed and reliability.
- The frontend is a static Bootstrap app with real backend calls; it is not a React/Next application.

## Validation

Run:

`$env:APP_ENV='test'; py -m pytest backend/tests -q`

The current codebase reports a green backend regression suite.
