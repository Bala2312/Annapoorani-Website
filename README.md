# Cloud Kitchen Inventory & AI Management System

## Status overview

Implemented:
- Menu, SOP, guest orders, production batches, stock allocation, measured usage/returns/waste/shortage, reconciliation, reports, audit logging, and AI observations
- Customer-facing SOP dish descriptions/labels, per-dish menu prices, checkout subtotal and configurable GST (18% default)
- Dated Tamil Nadu mandi prices from Dharun/AGMARKNET, persisted snapshots, explicit ₹/quintal-to-₹/kg conversion, cached fallback, and source/reporting-date display
- EOD ingredient costing from measured Chef Log quantities where available and SOP/order estimates otherwise, with unavailable prices left unpriced and a rough GST-exclusive profit/loss estimate
- Persisted service-lock forecast recommendations and daily comparison against measured Chef Log results
- Startup guards that permit destructive reset only for explicitly opted-in test SQLite, with no automatic demo-data seeding
- HttpOnly cookie sessions, signed double-submit CSRF protection, bearer-token API compatibility, and retained RBAC checks
- Customer order email/SMS status notifications, account contact re-verification, password changes, account export/deletion, printable order receipts, and customer-support tickets with private image attachments and feedback-gated closure
- Zero-rated GST support, per-channel order notification opt-ins, admin outbox inspection/retry, and email alerts for new support tickets
- Generic, rate-limited password recovery and administrator TOTP MFA with one-time recovery codes
- Content Security Policy, secure response headers, frontend output escaping, and a tracked favicon
- Separate liveness and database-readiness endpoints, including production Alembic revision and Redis checks
- Configurable public-order/login/OTP rate limits with an atomic Redis sliding-window backend for deployable environments
- SQLite/PostgreSQL backup tooling, 24-hour retention, guarded disposable restore utilities, and Windows Task Scheduler registration scripts
- Vendor-neutral error monitoring with safe logging fallback and an optional HTTPS webhook adapter

Not production-ready:
- Public ordering stays disabled by default in staging/production. It can be enabled only with the deployment opt-in, an enabled admin setting, and manual payment/order confirmation; fees and owner-approved checkout/refund policies still require configuration. No payment gateway is included.
- Production email/SMS delivery, password recovery, and support alerts require owner-configured, verified SMTP/Twilio destinations. Admin MFA is required by default in staging/production; set `PUBLIC_APP_URL` and a separate `MFA_ENCRYPTION_KEY` in the deployment secret store and enroll every admin before cutover.
- Order notification delivery is at-least-once. Admins can inspect and requeue exhausted messages in Settings; requeues are audited and may result in duplicates if a provider accepted an earlier attempt.
- Deployable environments require an owner-provisioned TLS Redis URL (`rediss://`); Redis outages fail rate-limited requests closed and cause readiness to fail.
- Windows backup and mandi refresh tasks are installed locally; the backup uses `%LOCALAPPDATA%\AnnapooraniBackups` with 24-hour retention. PostgreSQL restore rehearsal still requires an accessible disposable database.
- External webhook delivery requires an owner-provisioned HTTPS endpoint/token. SMS, payment, and customer-contact integrations remain unconfigured.
- Existing inline styles require `style-src 'unsafe-inline'`; inline scripts and event-handler attributes are prohibited by the CSP.

## Stack

- Backend: FastAPI, SQLAlchemy 2.x, Pydantic
- Database: PostgreSQL for production; SQLite for testing
- Frontend: HTML, CSS, JavaScript, Bootstrap 5
- ML: pandas, NumPy, scikit-learn, statsmodels, joblib
- Testing: pytest, pytest-asyncio, FastAPI TestClient

## Project structure

- `backend/app` â€” FastAPI routes, services, DB models, and ML utilities
- `backend/tests` â€” backend regression tests
- `frontend` â€” static HTML/CSS/JS screens
- `scripts` â€” seeding and utility scripts

## Environment variables

Use `.env.example` as a safe local-development template. It contains no production credentials. Deployable environments require PostgreSQL, unique `SECRET_KEY` and `MFA_ENCRYPTION_KEY` values of at least 32 characters, HTTPS `PUBLIC_APP_URL`, explicit CORS/CSP origins, and owner-approved business configuration. `APP_ENV` and `DEPLOYMENT_ENV` must match in staging and production. Set `ADMIN_MFA_REQUIRED=true`, `RATE_LIMIT_BACKEND=redis`, and an owner-provisioned TLS `REDIS_URL=rediss://...`; never use a development memory backend in a deployable environment. Configure `CUSTOMER_PASSWORD_RESET_TTL_MINUTES` between 5 and 120 and verified SMTP so reset messages can be delivered. Test mode requires an explicit SQLite URL ending in `*_test.db` or `*_test.sqlite3`, plus `ALLOW_TEST_DATABASE_RESET=true`. Test mode cannot run with a staging/production deployment setting.

## Run locally

1. Create a Python virtual environment.
2. Install dependencies:
   `pip install -r backend/requirements.txt`
3. Copy `.env.example` to `.env`. The development example uses a local SQLite database; development startup creates missing tables without dropping existing data or adding sample data.
4. Start the backend from the project root:
   `py -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000`
5. Open `http://127.0.0.1:8000/`. FastAPI serves the public site and the admin pages.

For PostgreSQL development or deployment, set `DATABASE_URL` to the selected PostgreSQL database and apply Alembic migrations before starting the application:

`py -m alembic -c backend\alembic.ini upgrade head`

PostgreSQL migration SQL generation passed. The pricing/market migration was applied to the configured local PostgreSQL database after a verified backup; no remote or production database was accessed.

### Local ordering and admin access

- Local development creates the bootstrap admin on the first login: username `admin`, password `admin123`.
- These are development-only defaults. Set `DEFAULT_ADMIN_USERNAME` and a strong `DEFAULT_ADMIN_PASSWORD` in `.env` before sharing the development server. Production and staging do not create a default admin; provision an administrator separately.
- Sign in at `/pages/login.html`, then define an inventory-backed SOP for each dish in the SOP page.
- In Orders, select dishes with SOPs, set each customer price, and choose **Open service**. Customers can add items and place guest orders from the public Menu and Checkout pages without creating a staff account.
- Choose **Lock Service** to stop new orders. The admin Orders page then shows the SOP-based ingredient pull list, current available stock, recommended use, shortages, and whether predictions use historical/trained ML corrections or the deterministic SOP baseline.
- Local development checkout shows configured pricing and creates an unconfirmed, uncharged order request. It does not collect payment or imply order confirmation. Production/staging submissions remain disabled until `PUBLIC_ORDERING_ENABLED=true`, the admin ordering setting is enabled, and both payment and order-confirmation modes are `manual`; the public settings display and API enforce the same effective gate.

### Health checks

- `GET /health/live` reports whether the API process is responsive.
- `GET /health/ready` and `GET /api/health/ready` report database connectivity, current/head Alembic revisions, and rate-limit backend status. Deployable environments return HTTP 503 when the database, schema revision, or Redis is unavailable/out of date.
- Production migrations remain an explicit deployment step: `py -m alembic -c backend\alembic.ini upgrade head`. The application never runs migrations automatically at startup.

### Database backup

Run the backup command from the project root so relative SQLite `DATABASE_URL` paths resolve the same way as the application. Keep the output directory private and outside source control:

```powershell
$env:PYTHONPATH = "$PWD\backend"
py -m app.ops.database_backup --output-dir "$env:LOCALAPPDATA\AnnapooraniBackups"
```

Install the approved daily Windows tasks (backup at 02:00 local time, mandi refresh at `MANDI_REFRESH_TIME`, default 11:00) from the project root:

```powershell
.\backend\scripts\register_operational_tasks.ps1
```

The backup task writes to `%LOCALAPPDATA%\AnnapooraniBackups` and removes recognized archives older than 24 hours. PostgreSQL backups use `pg_dump` and require that executable on `PATH`. To run either job manually, use `backend\scripts\run_database_backup.ps1` or `backend\scripts\run_mandi_refresh.ps1`.

SQLite restore is limited to a new test-mode file under the OS temporary directory. PostgreSQL restore is limited to a new loopback database named `annapoorani_restore_test_<suffix>`, `APP_ENV=test`, and explicit `ALLOW_DISPOSABLE_POSTGRES_RESTORE=true`. A backup was restored and verified in a disposable local PostgreSQL database, which was then removed. Never point either restore tool at production.

### Market prices, EOD costing, and forecast validation

The Reports page shows only provider-reported Tamil Nadu wholesale prices with reporting dates and ₹/kg conversion. A daily Task Scheduler job refreshes all commodities from Dharun Mandi (AGMARKNET/data.gov.in); successful snapshots remain in the configured database when the provider is unavailable. Admins can request an on-demand refresh. Configure `MANDI_API_BASE_URL` and `MANDI_REFRESH_TIME` in `.env` to replace the provider or schedule time. An optional direct data.gov.in fallback is available with its owner-provided `DATA_GOV_IN_API_KEY` and `DATA_GOV_IN_RESOURCE_ID`; if all sources fail, stored prices are retained. For Supabase Postgres, set `DATABASE_URL` to the Supabase connection string and apply Alembic migrations before starting the app.

Generate EOD from the Dashboard for its displayed service date. Costs use measured Chef Log values when recorded and SOP-based order estimates where actuals are missing. Missing market or menu prices remain unavailable; the rough result excludes GST and is explicitly not full profit because gas, labour, packaging, rent, delivery, and other overheads are excluded. Forecast validation compares the saved service-lock recommendations with measured Chef Log actuals; no actuals or prices are fabricated.

### Sessions, security, and monitoring

The first-party frontend authenticates with an HttpOnly, SameSite=Lax session cookie and a signed CSRF token for unsafe requests. The session cookie is Secure in staging/production; legacy bearer authentication remains available for API clients. Login/session responses are marked `Cache-Control: no-store`. The CSP disallows inline scripts and script event-handler attributes. Set `MONITORING_WEBHOOK_URL` (HTTPS) and optionally `MONITORING_WEBHOOK_TOKEN` in `.env` to send sanitized server-error and scheduled-job failure notifications to an owner-selected webhook. Without it, monitoring falls back to application logs.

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
- `POST /api/reports/eod/{report_date}`
- `GET /api/reports/market-prices`
- `POST /api/reports/market-prices/refresh`
- `GET /api/reports/forecast-validation`
- `GET /api/reports/weekly`
- `GET /api/reports/forecast`
- `GET /api/reports/purchase-recommendations`
- `GET /api/orders/mine/{order_id}/invoice`
- `POST /api/customer/account/password`
- `POST /api/customer/account/email/request` / `POST /api/customer/account/email/confirm`
- `POST /api/customer/account/phone/request` / `POST /api/customer/account/phone/confirm`
- `GET /api/customer/account/export` / `DELETE /api/customer/account`
- `POST /api/support/tickets` / `GET /api/support/tickets/mine`
- `GET /api/support/tickets` / `POST /api/support/tickets/{ticket_id}/resolve` (ticket permission)

## Frontend pages

- Login
- Dashboard
- SOP
- Inventory
- Orders
- Chef Log
- Reports
- Settings
- Customer Profile, Orders, and Support
- Admin Support Tickets

## AI architecture

The project uses a deterministic SOP/BOM baseline and a simple learning layer on top of it. The AI logic persists observations and model health metrics, but it does not replace the configured operational workflow and it does not fabricate predictions without historical data.

## Production notes

- Production database should be PostgreSQL.
- Test execution is intentionally isolated to SQLite for speed and reliability.
- The frontend is a static Bootstrap app with real backend calls; it is not a React/Next application.
- Daily backup and mandi refresh tasks are installed locally; external webhook delivery still requires owner credentials and an endpoint.
- Admin Settings, Policies, and Prices support operational configuration, text/PDF policies, GST/delivery/extra fees, and dish pricing.
- Customer accounts have order history and pre-payment cancellation.
- Docker Compose is available only as a local development package; production uses a provisioned PostgreSQL database and `rediss://` Redis URL.
- Contact enquiries are stored securely in the database for authorized review; no email or SMS integration is required.
- Contact email delivery uses Gmail SMTP when configured. Official verification codes are sent to `sriannapoorani.vegdelight@gmail.com`; the official phone is `+91 63698 99411`.
- Order status email and SMS use the configured Gmail SMTP/Twilio adapters. Set `BUSINESS_ADDRESS` and, where applicable, `BUSINESS_GSTIN` to complete receipt business details. Receipts are printable HTML that customers can save as PDF; the system does not claim a GST tax invoice unless the business supplies its applicable registration details.
- Customer support is available to registered customers at `/pages/support.html`; new tickets alert staff in-app, and admins manage a paginated queue at `/pages/tickets.html`. A ticket enters `awaiting_feedback` when resolved and becomes `closed` only after customer feedback is submitted.
- Order screens refresh by polling; this is near-real-time, not WebSocket/push delivery. Order notifications are outbox-backed, but retries require a scheduled worker and may be delivered more than once after a process crash.
- See [DEPLOYMENT.md](./DEPLOYMENT.md) for migration, rollback, backup/restore, and Redis guidance.

## Validation

Run:

```powershell
$env:APP_ENV='test'
$env:DEPLOYMENT_ENV='test'
$env:DATABASE_URL='sqlite:///./validation_test.db'
$env:ALLOW_TEST_DATABASE_RESET='true'
py -m pytest backend/tests -q
```

The authoritative latest test count and outstanding launch gates are recorded in [LAUNCH_READINESS.md](./LAUNCH_READINESS.md).
