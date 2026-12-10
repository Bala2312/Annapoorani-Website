# Cloud Kitchen Inventory & AI Management System

## Status overview

Implemented:
- Operational backend: menu, SOP, orders, production batches, inventory allocation, yield logging, waste decomposition, service reconciliation, EOD summaries, notifications, audits, reports, AI learning records
- Bootstrap 5 frontend pages wired to the actual FastAPI backend
- SQLite test configuration for backend validation

Partially implemented:
- RBAC enforcement and protected routes
- Market-price ingestion from external feed providers
- Full persistent settings/configuration APIs
- Historical SOP versioning UI beyond dish creation

Planned:
- Chatbot layer, optional LLM functionality, advanced forecasting models beyond the current simple baseline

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

Use `.env.example` as the template. Typical values include:
- `APP_ENV=development` or `test`
- `DATABASE_URL=postgresql://...` for production

## Run locally

1. Create a Python virtual environment.
2. Install dependencies:
   `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and update values for your local database.
4. Apply the project-root Alembic migrations:
   `py -m alembic -c backend\alembic.ini upgrade head`
5. Start the backend from the project root:
   `py -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000`
6. Open `http://127.0.0.1:8000/`. FastAPI serves the public site and the admin pages.

### Local ordering and admin access

- Local development creates the bootstrap admin on the first login: username `admin`, password `admin123`.
- These are development-only defaults. Set `DEFAULT_ADMIN_USERNAME` and a strong `DEFAULT_ADMIN_PASSWORD` in `.env` before sharing the development server. Production and staging do not create a default admin; provision an administrator separately.
- Sign in at `/pages/login.html`, then define an inventory-backed SOP for each dish in the SOP page.
- In Orders, select dishes with SOPs and choose **Open service**. Customers can add items and place guest orders from the public Menu and Checkout pages without creating a staff account.
- Choose **Lock Service** to stop new orders. The admin Orders page then shows the SOP-based ingredient pull list, current available stock, recommended use, shortages, and whether predictions use historical/trained ML corrections or the deterministic SOP baseline.
- Prices and online payments are not configured; checkout is pay-at-collection and the kitchen confirms the amount.

### Local PostgreSQL development

The application uses PostgreSQL for local development and SQLite only for the dedicated test environment. The canonical database string is:

`postgresql+psycopg://postgres:postgres@127.0.0.1:5432/cloud_kitchen`

This is loaded from `.env` and used by both the application and Alembic.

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
