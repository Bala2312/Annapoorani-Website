# Deployment, Migration, and Recovery

## Safety boundaries

- Development and test use SQLite; production and staging use PostgreSQL.
- Public ordering is disabled by default. Deployable environments require the explicit `PUBLIC_ORDERING_ENABLED=true` deployment gate, the persisted admin setting, and manual payment and order-confirmation modes.
- Deployable environments require a unique 32-character `SECRET_KEY`, explicit CORS/CSP origins, and Redis over `rediss://`.
- Production or staging credentials belong in the deployment secret store, never in source or `.env`.
- Docker Compose is a local development package and is not a production deployment.

## Configuration

Copy `.env.example` locally. Required deployable values include:

- `APP_ENV=production`
- `DEPLOYMENT_ENV=production`
- `DATABASE_URL=postgresql+psycopg://...`
- `SECRET_KEY=<unique private secret>`
- `MFA_ENCRYPTION_KEY=<separate unique private secret of at least 32 characters>`
- `CORS_ALLOW_ORIGINS=https://<approved-domain>`
- `CSP_CONNECT_SRC=https://<approved-domain>`
- `PUBLIC_APP_URL=https://<approved-domain>`
- `ADMIN_MFA_REQUIRED=true`
- `CUSTOMER_PASSWORD_RESET_TTL_MINUTES=30` (allowed range: 5–120)
- `RATE_LIMIT_BACKEND=redis`
- `REDIS_URL=rediss://<approved-tls-redis-host>/<database>`

Optional integrations remain fail-safe: Twilio SMS, data.gov.in/Agmarknet fallback, and monitoring webhook.
Set `BUSINESS_ADDRESS` and (only if applicable) `BUSINESS_GSTIN` in the deployment secret/config store so receipts show the owner-supplied legal business details.
For production ordering, set `PUBLIC_ORDERING_ENABLED=true` only after prices, fees, business policies, and manual collection/confirmation procedures have been approved; then enable ordering in Admin Settings. The public settings endpoint and order API share this effective gate. Online payment and automatic confirmation are deliberately not enabled by this path.

## Gmail SMTP and official OTP setup

1. Sign in to `sriannapoorani.vegdelight@gmail.com`.
2. Enable Google two-step verification.
3. Open Google Account > Security > 2-Step Verification > App passwords.
4. Create an app password for “Mail”.
5. Set these deployment secrets:
   - `SMTP_HOST=smtp.gmail.com`
   - `SMTP_PORT=587`
   - `SMTP_USERNAME=sriannapoorani.vegdelight@gmail.com`
   - `SMTP_PASSWORD=<Gmail app password>`
   - `SMTP_FROM=sriannapoorani.vegdelight@gmail.com`
   - `SMTP_USE_SSL=false`
6. Set `SMS_PROVIDER=twilio` and owner-approved Twilio secrets if phone OTP is required:
   - `TWILIO_ACCOUNT_SID`
   - `TWILIO_AUTH_TOKEN`
   - `TWILIO_PHONE_NUMBER`
7. The official verification destinations are:
   - `ADMIN_VERIFICATION_EMAIL=sriannapoorani.vegdelight@gmail.com`
   - `ADMIN_VERIFICATION_PHONE=+916369899411`

Do not place SMTP app passwords or Twilio credentials in source control or `.env.example`.

Order updates use the same SMTP and Twilio settings. Each enabled-channel message is persisted in the order outbox in the same transaction as the order change, then attempted immediately. The API reports `sent`, `queued`, `failed`, `disabled`, or `no_recipient`; retries use exponential backoff and the scheduled job below must run at least once per minute. Configure at least one provider before relying on delivery. Delivery is at-least-once: a process crash after provider acceptance but before the sent state is saved can cause a duplicate.

Customer profiles independently control email and SMS order-status updates. Disabled channels are not queued; the customer's in-app order notifications are unaffected. Guest checkout has no saved profile and continues to use the available contact channels.

## Twilio setup for later

1. Create or sign in to Twilio Console.
2. Activate an account and purchase or obtain an approved sender phone number.
3. Copy the Account SID and Auth Token from the Twilio Console.
4. Set `SMS_PROVIDER=twilio`.
5. Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_PHONE_NUMBER`.
6. For a Twilio trial account, verify `+916369899411` as a destination before sending SMS to it.

When Twilio is not configured, mock/local OTP remains available only in test/development and production always requires a configured official channel.

## Migration procedure

1. Take a verified database backup.
2. Run `python -m alembic -c backend/alembic.ini current`.
3. Run `python -m alembic -c backend/alembic.ini upgrade head`.
   The latest migration adds channel preferences, password-reset tokens, and administrator MFA data.
4. Call `/api/health/ready` and confirm `migration_status=current`.
5. Run the release smoke test in staging.

Application startup does not auto-migrate staging or production.

## Rollback

Operational migrations preserve data and some migrations do not support destructive downgrade. For a release rollback:

1. Restore the application image/binary to the previous release.
2. Restore the backed-up database before starting the previous application.
3. Do not use `alembic downgrade` as a replacement for data backup/restore.
4. Verify liveness, readiness, login, and the target kitchen workflow.

## Backup and restore

SQLite backups and disposable restores:

```powershell
$env:APP_ENV="test"
$env:DATABASE_URL="sqlite:///./restore_test.db"
python -m app.ops.database_backup --output-dir C:\Temp\AnnapooraniBackups --retention-days 1
python -m app.ops.database_backup --restore-sqlite C:\Temp\AnnapooraniBackups\database.sqlite3 --target C:\Temp\restored.sqlite3
```

PostgreSQL uses `pg_dump` and the guarded disposable restore tool. Restore targets must be loopback databases named `annapoorani_restore_test_<suffix>`.

Windows operational Task Scheduler scripts are under `backend/scripts/`. They require the interactive Windows account to remain signed in.

## Cloud mandi refresh schedule

Run the existing one-shot job from a cloud scheduler or container-job service, not as an in-process timer in each API replica. The container command is:

```text
python -m app.ops.mandi_refresh_job
```

The Linux runner is `backend/scripts/run_mandi_refresh.sh`; Windows Task Scheduler uses `backend/scripts/run_mandi_refresh.ps1`. Schedule the cloud job once daily at the configured `MANDI_REFRESH_TIME` in `BUSINESS_TIMEZONE` (default 11:00 Asia/Kolkata). Configure the same private production database, mandi-provider values, production runtime settings, and monitoring webhook via the cloud secret manager. Do not copy production credentials into a workflow file. The job exits non-zero on provider/database failure and emits sanitized success/failure monitoring events, so the cloud scheduler can alert on failed executions. For Cloud Run, use a Cloud Run Job with this command and trigger it with Cloud Scheduler in the Asia/Kolkata timezone; for other providers, configure the equivalent scheduled container task.

## Customer accounts, receipts, and support

After applying migrations, customers can change passwords, verify a replacement email or phone using a fresh OTP, download account data, or request account deletion from Profile. The export includes account/profile/address data, order and refund/tax/fee/item details, support conversations and attachments, and account notifications. Deletion permanently removes the customer user row, profile, addresses, tickets and attachments, linked order notification outbox records, and anonymizes personal fields on linked historical orders while preserving order totals for business records.

`/api/orders/mine/{order_id}/invoice` returns a private, printable HTML receipt for its owner; administrators can use `/api/orders/{order_id}/invoice`. Receipt totals use the GST rate and fees captured on that order. Configure the true legal business address and tax registration information before relying on the receipt for accounting or statutory purposes.

Ticket images are private database attachments. Only JPEG, PNG, and WebP files are accepted (maximum four files, 5 MB each, 10 MB per message). Customers can create/reply to tickets and attach their own images. New tickets create in-app alerts and send a concise email alert to active staff with ticket-management permission. SMTP errors are reported in monitoring and surfaced as `admin_email_status`; ticket creation remains committed. The alert does not include attachment data or complaint text. The admin queue is paginated and loads conversation details on demand. Admins can reply and mark a ticket resolved; it remains open as `awaiting_feedback` until the customer submits a 1–5 rating and comment, at which point it closes.

Order email/SMS updates are written to the database outbox in the same transaction as the order change, attempted immediately, and retried with exponential backoff. Schedule `python -m app.ops.order_notification_job` at least once per minute in the production scheduler to retry failed deliveries. Configure SMTP and/or Twilio before launch; exhausted deliveries are reported through the monitoring adapter.

Admins can inspect the paginated, recipient-masked order outbox in Settings and requeue exhausted `failed` messages. Requeue actions are audited and available only for administrators. Delivery is at-least-once: provider acceptance followed by a process failure can cause duplicates. Customer emails on admin replies/resolution remain synchronous and are not retried through the order outbox.

Password reset requests always return the same response for known and unknown addresses. A reset email is sent only when the account is active and SMTP is configured. Links use `PUBLIC_APP_URL` (never the incoming Host header), expire after the configured 5–120 minutes, and contain a single-use token whose hash alone is stored. Resetting the password revokes existing sessions and outstanding reset/MFA challenges. Configure and verify SMTP delivery before relying on this workflow.

Administrator MFA is required by default in staging/production (`ADMIN_MFA_REQUIRED=true`). Admins without enrollment receive a five-minute setup challenge after password verification and must enroll an authenticator before gaining a session. Recovery codes are displayed once and must be saved securely. TOTP secrets are encrypted at rest using the separate `MFA_ENCRYPTION_KEY`; keep this key stable and backed up in the deployment secret manager. Rotating it without a planned MFA recovery procedure will prevent enrolled admins from verifying their TOTP secrets. All admin accounts need a reachable authenticator before production cutover.

## Remaining release gates

- Provision a staging deployment and production-like PostgreSQL/Redis; apply migrations and verify readiness, rollback, restore, and proxy/CORS/CSP behavior.
- Configure and verify SMTP/Twilio, `PUBLIC_APP_URL`, MFA key custody and admin enrollment, monitoring, and cloud schedules for database backups, mandi refreshes, and notification retries.
- Provide owner-approved business contact, invoice address/tax details, prices/fees, and manual order/payment/refund procedures.

See [LAUNCH_READINESS.md](./LAUNCH_READINESS.md) for the full current checklist. A payment gateway is not included.

## Redis

Production must use a TLS `rediss://` URL. A Redis outage fails rate-limited authentication and public-order requests closed and makes readiness unavailable.

## Uploads without R2 and the first admin (Dec 2026)

- Admin uploads (dish photos, policy PDFs) are stored in the database table
  `stored_files` when `UPLOAD_STORAGE=database`, which is the default on
  Cloudflare Workers and is set in `wrangler.jsonc`. No R2 bucket is needed.
  Set `UPLOAD_STORAGE=r2` and add an `UPLOADS` R2 binding to switch to R2 later.
  Local development keeps writing files under `frontend/assets` (`local`).
- Run migration `20261218_0010` (creates `stored_files`) before deploying.
- Production never creates a default admin. Create the first one with
  `.venv\Scripts\python.exe scripts\create_admin.py` (reads `DATABASE_URL`
  from `.env`; use `--env-file .env.local-dev` for the Neon dev branch).

## Customer email (Gmail SMTP mailer Worker, Dec 2026)

Sign-up codes and order emails are sent from `anulavanya2026@gmail.com` by a
small private Worker in `mailer/` ("annapoorani-mailer"), which the API Worker
reaches through the `MAILER` service binding. The Google app password is a
Worker secret and is never written to a file:

```
npx wrangler secret put SMTP_PASSWORD --config mailer/wrangler.jsonc   # paste the 16-letter app password
npx wrangler deploy --config mailer/wrangler.jsonc                      # deploy the mailer first
npx wrangler deploy                                                     # then the API Worker (annapoorani-api)
npx wrangler deploy --config edge/wrangler.jsonc                        # then the public site
```

Local runs (uvicorn) send through Gmail directly with `SMTP_HOST=smtp.gmail.com`,
`SMTP_PORT=465`, `SMTP_USE_SSL=true`, `SMTP_USERNAME`/`SMTP_FROM` = the Gmail
address and `SMTP_PASSWORD` = the app password, in a git-ignored `.env`.

Admin MFA is off by default (`ADMIN_MFA_REQUIRED=false`): a correct username and
password signs staff and admins straight in.

## Running on Workers Free (Dec 2026)

The API runs inside one Durable Object (`KitchenApi` in
`backend/cloudflare_worker.py`). On the free plan an ordinary Worker request
gets 10 ms of CPU, which most API requests exceed; a Durable Object request gets
30 seconds. The edge Worker calls the object directly, repeats reads and order
placement if the object restarts mid-request. The hourly job belongs to the API
Worker.

Deploy the API Worker first, then check it through a temporary copy of the site
before switching the real one:

```powershell
npx wrangler deploy                                                          # API; the live site keeps using the old route
npx wrangler deploy --config edge/wrangler.jsonc --name annapoorani-check    # temporary copy that uses the Durable Object
# read-only checks on the annapoorani-check URL, then:
npx wrangler deploy --config edge/wrangler.jsonc                             # the real site
npx wrangler delete --name annapoorani-check                                 # do not leave the copy online
```

To go back, roll back the edge Worker only (`npx wrangler rollback --config
edge/wrangler.jsonc`): the API Worker still answers the old route.

Always test a fresh start under load: restart `wrangler dev` (or deploy the copy)
and make the very first API requests 5 at the same time. Requests that wait for a
lock another suspended request holds never finish, and the object is reset after
30 s of CPU. This only shows before the first connection has completed.

Free limits that still apply: 100,000 API requests a day (resets 05:30 India
time), and Neon's 100 CU-hours a month, which is about 400 hours of the database
being awake at its smallest size. An open, visible kitchen page keeps it awake.
