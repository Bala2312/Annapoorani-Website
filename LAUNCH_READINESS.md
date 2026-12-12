# Annapoorani Launch Readiness

## Status

**Not ready for production deployment.** Public production ordering remains off by default and requires an explicit deployment opt-in, an enabled admin setting, and manual payment/order confirmation. Menu prices, GST, dated Tamil Nadu market pricing, EOD costing, and measured forecast validation are implemented. Production deployment, production Redis, external alert delivery, and owner-dependent checkout integrations remain unverified or unconfigured.

## Completed technical work

- **Startup safety:** Test mode requires an explicit SQLite test database and `ALLOW_TEST_DATABASE_RESET=true`; it is rejected for staging/production. Only test startup may drop tables. Development SQLite initialization is additive. Production does not create/drop tables or seed demo dishes, ingredients, or stock.
- **Inventory and traceability:** Service locking/allocation remains transactional and idempotent. Chef Log records measured consumption, returns, waste, shortages, and yield; inventory movements and reconciliation use recorded actuals. The existing workflow regression tests remain green.
- **Authentication and access:** First-party login issues an HttpOnly, SameSite=Lax session cookie (Secure in staging/production) and a signed CSRF cookie. Unsafe cookie-authenticated requests require a matching signed CSRF token. Bearer authentication remains available for existing API clients; logout revokes tokens, login/session responses are `no-store`, and existing RBAC tests pass. The frontend no longer persists bearer tokens in localStorage; it stores only the non-secret user profile.
- **CSP/XSS and browser headers:** CSP disallows inline scripts and event-handler attributes, restricts connections to explicit configured origins, and adds `base-uri`, `object-src`, and `frame-ancestors` protections. Responses also set content-type, framing, referrer, permissions, and opener protections; deployable environments add HSTS and `upgrade-insecure-requests`. Dynamic backend values in reviewed HTML sinks are escaped or converted to numeric values. Login redirect targets are restricted to same-origin paths.
- **Known CSP exception:** Existing presentation uses inline styles, so `style-src 'unsafe-inline'` remains. It does not enable inline scripts. Removing this exception requires migrating existing inline style attributes/blocks.
- **Favicon and page requests:** All HTML pages reference the tracked favicon; `/favicon.ico` redirects to `/favicon.svg`.
- **Distributed rate limits:** Public orders, login, and OTP have configurable limits. Deployable environments require Redis over TLS (`rediss://`); Redis uses an atomic server-time sliding window and hashed client identities. Requests fail closed when Redis is unavailable, and readiness reports it. Development/test may use the per-process in-memory limiter.
- **Health and schema readiness:** Liveness is independent of database readiness. Readiness reports database, rate-limit, and Alembic current/head revisions; staging/production return HTTP 503 when the database/Redis is unavailable or migrations are missing/behind. Migrations are not run automatically during startup.
- **Pricing and EOD:** Admin menu items accept unit prices; customer checkout uses the configured GST rate (18% default). EOD reporting prices measured Chef Log usage or SOP/order estimates only with dated reported market prices. Incomplete prices remain unavailable; rough profit/loss excludes GST, gas, labour, and other overheads.
- **Market prices:** Dharun Mandi is the no-key primary source; an optional data.gov.in fallback requires an owner-provided API key/resource ID. Validated snapshots are stored in the configured SQLAlchemy database, retained when refresh fails, and displayed with reporting dates and ₹/kg conversion. The initial live refresh saved **7,070 rows across 81 commodities**, dated **2026-12-11**. Refresh updates matching records and adds new ones without deleting unmatched prices or other business data.
- **Forecast validation:** The per-service forecast recommendation is saved at service lock and compared daily with measured Chef Log quantities. Missing actuals remain pending rather than being fabricated.
- **Backup and recovery:** Daily Windows Task Scheduler tasks are registered for backup at 02:00 and mandi refresh at 11:00 local time. Backups go to `%LOCALAPPDATA%\AnnapooraniBackups` with 24-hour retention. A PostgreSQL backup was restored and checked in a loopback disposable test database, which was then removed. The tasks use the current Windows user with an interactive logon, so the user must be signed in.
- **Monitoring:** Server errors, job failures, and successful operational job events use a vendor-neutral adapter with safe logging fallback. Configure `MONITORING_WEBHOOK_URL` and optionally `MONITORING_WEBHOOK_TOKEN` to deliver events to an owner-selected HTTPS endpoint; external delivery is not configured.
- **Configuration:** Business timezone/cutoff, contact data, order confirmation/payment mode, expense categories, staff permissions, operational policies, Redis, backup settings, market-provider fallback, and monitoring are configurable. No external prices or business policies were fabricated. Public ordering defaults off in staging/production pending delivery, payment, confirmation, and refund policies.
- **Customer operations:** Order notifications use a transactional outbox with retry scheduling; support replies work in the customer UI, new tickets alert staff in-app, and the admin ticket queue is paginated. Account exports include order/ticket details and account notifications; account deletion removes the user and linked outbox records while anonymizing historical orders.
- **Account security gap:** Customers can change a known password, but there is no self-service forgotten-password recovery flow or administrator multi-factor authentication.
- **Communication preferences:** Customer preferences are stored, but order email/SMS delivery does not yet use them to suppress channels.
- **Known release blocker:** A configured GST rate of `0` is accepted, but truthy fallbacks in checkout and order/invoice calculations replace it with `18`. Correct these fallbacks or reject zero GST consistently before relying on zero-rated orders.

## Validation and actual results

- **Backend:** `pytest backend/tests -q` — **107 passed, 2 warnings**. Remaining warnings are dependency deprecations.
- **Security/readiness coverage:** Tests cover cookie sessions and CSRF, bearer compatibility, RBAC, production configuration guards, Redis limiter behavior/fail-closed behavior, liveness/readiness, missing/behind schema states, deployable security headers, backup retention/SQLite restore, and disposable PostgreSQL restore guards.
- **Frontend syntax:** `node --check` passed for every `frontend/js/*.js` file.
- **Browser smoke test:** A fresh test-only server and SQLite database were used. All **18 tested public/admin page routes returned HTTP 200**. No same-origin HTTP errors, failed same-origin requests, page exceptions, or console errors were observed. Login established a working cookie session; the bearer token was absent from localStorage; an external redirect target fell back to the dashboard. The favicon resolved successfully, the cart indicator appeared on all five public pages, and a malicious-looking dish name rendered as text rather than injected markup.
- **Latest support browser check:** On 2026-12-12, a test customer logged in, submitted a ticket reply, and saw it persist; an admin loaded the paginated queue and opened ticket details. This was a targeted workflow check, not a full cross-browser/device acceptance pass.
- **Market/EOD/forecast:** Focused tests cover per-quintal conversion, provider fallback, fixed GST, no duplicate SOP costing, missing-price profit suppression, and saved-forecast validation.
- **Migrations and PostgreSQL:** PostgreSQL offline SQL generation passed through the new `20261212_0006` outbox migration. A full historical SQLite upgrade is blocked by an older migration that uses PostgreSQL-only `ALTER COLUMN ... TYPE`. A local PostgreSQL backup was restored and verified against the Alembic revision in a disposable test database, then that database was removed. Use a newly provisioned staging database for a live migration rehearsal.
- **Redis:** Redis server binaries/service were not available locally. Limiter atomicity and failure behavior were tested with fakes; no live Redis integration test was possible.
- **Test isolation:** Backend tests now honor an explicitly supplied test database URL while keeping the test deployment mode, so verification can use a fresh `*_test.db` instead of reusing an existing test file.

## Ready now

- Local development and SQLite-backed regression tests.
- First-party cookie/CSRF flow, legacy bearer API clients, and existing RBAC.
- Static site pages, favicon, current frontend assets, and the tested menu/cart rendering.
- Local liveness/readiness endpoints and production checks that block stale/missing schemas or unavailable Redis.
- Scheduled local backup/mandi tasks and a verified local PostgreSQL backup restore rehearsal.

## Pending configuration or owner input

Provide/approve these before production use; none were guessed:

1. Hosting provider, deployment region, production domain, TLS/DNS ownership, and production database.
2. Owner-provisioned Redis TLS URL and credentials for distributed rate limiting.
3. Approved delivery fees, manual order-confirmation and payment-collection procedures, cancellation/refund policies, and checkout behavior. No payment gateway is included; public production ordering remains disabled until deployment and admin opt-ins are both set.
4. Business phone and email destinations for contact enquiries and order communications.
5. Twilio account SID, auth token, sender number, and approval to enable SMS.
6. Optional data.gov.in fallback API key and resource ID; Dharun Mandi works as the primary source without a key.
7. Approved privacy, cancellation, refund, and allergy policies.
8. Confirmation of business timezone and service-day cutoff. Current configurable defaults are `Asia/Kolkata` and `00:00`.
9. Approved staff roles/permission overrides, expense categories, and operational policies if current configuration is insufficient.
10. HTTPS monitoring webhook endpoint/token, if external error and operational notifications are wanted.

## Not implemented or not yet verified

- Production hosting/domain/deployment, production database provisioning, and a staging/production PostgreSQL migration/restore rehearsal.
- Live Redis integration, Redis credentials, and deployment-specific reverse-proxy/network configuration.
- External monitoring/error-alert delivery until an owner endpoint/token is configured.
- Automated backup/mandi task execution beyond the locally verified backup/restore; task runs require the current user to be signed in.
- Payment gateway (out of scope), production provider credentials, external admin alert delivery, and production order/notification scheduler configuration.
- An operator-facing way to inspect and manually requeue notifications after they exhaust retries; exhausted records are monitored but remain failed.
- Self-service forgotten-password recovery and administrator multi-factor authentication.
- Enforcing saved customer communication preferences for order email/SMS.
- Final approved business policies and timezone/service-day cutoff.

## Safe release sequence

1. Supply owner decisions and provision deployment secrets/services out of band.
2. Run migrations and verify backup/restore on a newly provisioned disposable PostgreSQL staging database; confirm `/health/ready` reports the current Alembic revision and connected Redis.
3. Configure and test confirmation/payment, delivery, customer policies, contact routing, staff permissions, and an owner-approved monitoring webhook. Review the installed local backup/mandi task schedules.
4. Configure and verify SMTP and/or Twilio plus the scheduled notification retry job. Enable public ordering only after prices, policies, manual payment/confirmation, and production checkout are approved and end-to-end tested.
5. Deploy only with owner approval. No deployment, purchase, subscription, external account connection, or production database operation was performed here.
