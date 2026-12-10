# Annapoorani Launch Readiness

## Status

**Not ready for public production ordering or deployment.** The application has safer startup, inventory, authentication, and model-promotion behavior, but required business decisions and production integrations are still missing. No production database was accessed or changed, and no deployment or external account was connected.

## Completed

- **Startup safety:** Test mode requires an explicit SQLite database named `*_test.db` or `*_test.sqlite3` and `ALLOW_TEST_DATABASE_RESET=true`. Staging and production cannot run as test. Only test startup drops tables; development SQLite creates missing tables additively. Production does not create/drop tables or seed demo dishes, ingredients, or stock.
- **Inventory and traceability:** Service locking and stock allocation share a transaction and are idempotent. Chef Log records measured consumption, returns, waste, shortages, and yield. Returns and measured overuse create inventory movements; the yield audit records the actor and ingredient measurements. Reconciliation reports actual used/wasted quantities separately from returns and shortages.
- **Authentication and access:** Existing RBAC checks remain active. Logout revokes outstanding tokens through a user token version. Login, OTP, and public-order submissions have configurable per-process rate limits; public orders also have a honeypot. Invalid configured roles fail closed.
- **Production safeguards:** Public ordering defaults off in staging/production. Attempting to enable it before prices, taxes, delivery fees, and payment/confirmation behavior are implemented causes startup to fail. Mock SMS and development OTP disclosure are prohibited in deployable environments.
- **AI/ML reliability:** Ingredient-consumption training accepts only measured ingredient-level observations with no unresolved shortage. Actual yield and structured/unit-validated waste are recorded as separate observations. Candidate models are evaluated on a later time holdout and promoted only when they strictly beat the baseline/incumbent; artifacts are versioned. Free-form remarks are retained, but do not by themselves train ingredient-consumption recommendations.
- **Health and operations:** Separate liveness and database-readiness routes are available. Operational settings are exposed through a protected, read-only API and the Settings page; values are not saved to browser-local fake settings. The checkout UI states that an order is unconfirmed and uncharged.
- **Backups:** A PostgreSQL/SQLite backup command is provided. Restore is deliberately restricted to test-mode SQLite and a new file under the operating-system temporary directory. A temporary SQLite backup/restore round-trip passed.
- **Configuration template:** `.env.example` contains placeholders/empty values, not production credentials or invented business policies.

## Validation performed

- Backend: `python -m pytest backend\tests -q` — **68 passed**, 2 deprecation warnings (Starlette test-client API and Pydantic class-based config in `stock_master.py`).
- Order/inventory workflow: the end-to-end test created 10 SOPs, placed 20 guest orders, locked the service, recorded measured cooking usage, verified stock updates and reconciliation, and checked a subsequent ingredient recommendation.
- Security tests: authentication, RBAC, logout token revocation, login throttling, public-order throttling, and honeypot rejection passed.
- Health tests: liveness remains available while database readiness reports HTTP 503 when the database is unavailable.
- Frontend: `node --check` passed for checkout, settings, API, and Chef Log scripts. A temporary local browser run verified login, dashboard, Settings data loading, checkout rendering, and no JavaScript page errors. The temporary server and its isolated database were stopped/removed.
- Migrations: Alembic reports a single head (`20261210_0002`); offline PostgreSQL SQL generation completed through the full migration chain. No live PostgreSQL migration was run.
- **Important migration caveat:** the historical timezone migration uses PostgreSQL-specific column alterations and cannot be executed against SQLite. SQLite test startup uses guarded metadata setup rather than Alembic. Apply migrations first to a disposable PostgreSQL staging database and verify the resulting schema before production.

## Ready now

- Local development and automated tests using isolated SQLite.
- PostgreSQL backup generation when `pg_dump` is installed and the selected database is configured.
- Read-only operational settings, liveness/readiness checks, and existing kitchen workflows.
- The production application can start with public ordering disabled after valid PostgreSQL, secret, CORS, and deployment settings are supplied.

## Pending owner configuration

Provide and approve the following before launch; no values have been guessed:

1. Hosting provider, deployment region, production domain, TLS/DNS ownership, and production database/backup retention arrangements.
2. Actual dish prices, currency, tax treatment/rates, and delivery fees.
3. Whether customers pay online or by manual collection; if online, the selected payment gateway and its credentials. Also provide the actual order confirmation process.
4. Business phone number and email destination for contact enquiries and order communications.
5. Twilio account SID, auth token, sender number, and approval to enable SMS.
6. Official market-price provider/source and credentials, if market-price ingestion is required.
7. Approved privacy, cancellation, refund, and allergy policies.
8. Confirmation of the business IANA timezone and service-day cutoff. Current configurable defaults are `Asia/Kolkata` and `00:00`; confirm or replace them.
9. Approved staff roles/permission overrides and expense categories, if the current defaults/configuration are not sufficient.
10. Monitoring/error-alert provider and credentials, plus the backup schedule and retention period for the chosen host.

## Technical blockers / not implemented

- Production public ordering, pricing, taxes, delivery-fee calculation, payment processing, and configured order confirmation are not implemented. Do not enable public ordering in production.
- SMS, official market-price ingestion, monitoring/error alerts, customer enquiry delivery, hosting/domain setup, and deployment are not connected.
- Backup creation is available as a command, but scheduling and alerting are not installed. PostgreSQL restore has not been rehearsed; use a disposable PostgreSQL database and a host-specific runbook before relying on recovery.
- Rate limiting is in-memory and per application process. It does not coordinate across workers or survive restarts. Add a trusted reverse-proxy/WAF distributed limit before public launch; do not trust arbitrary forwarded-IP headers.
- Admin/staff bearer tokens remain in browser `localStorage`, so an XSS issue could expose them. Keep frontend dependencies and CSP/XSS controls under review; consider an HttpOnly secure-cookie session design before handling sensitive production traffic.
- PostgreSQL migration generation was checked offline only. A successful migration and restore rehearsal on the selected PostgreSQL provider remain release gates.
- Readiness currently checks database connectivity, not the current Alembic revision or schema compatibility. Migration status must be checked during deployment until a schema-readiness probe is added.
- A favicon request returns 404 in the browser; it does not affect application/API behavior but should be supplied before launch.

## Safe release sequence

1. Supply the owner decisions above and configure deployment secrets out-of-band.
2. Provision PostgreSQL and apply Alembic migrations to a disposable staging database; verify migration status, permissions, backup, and restore.
3. Configure and verify real prices, confirmation/payment behavior, privacy/allergy policies, contact routing, and staff access.
4. Enable public ordering only after the pricing and checkout workflow is implemented and tested end-to-end.
5. Configure edge rate limiting, monitoring/alerts, scheduled backups, and a rehearsed recovery procedure.
6. Deploy only after owner approval. No deployment or external integration was performed in this task.
