# Deployment, Migration, and Recovery

## Safety boundaries

- Development and test use SQLite; production and staging use PostgreSQL.
- Public ordering is disabled unless explicitly configured and payment/order policies are complete.
- Deployable environments require a unique 32-character `SECRET_KEY`, explicit CORS/CSP origins, and Redis over `rediss://`.
- Production or staging credentials belong in the deployment secret store, never in source or `.env`.
- Docker Compose is a local development package and is not a production deployment.

## Configuration

Copy `.env.example` locally. Required deployable values include:

- `APP_ENV=production`
- `DEPLOYMENT_ENV=production`
- `DATABASE_URL=postgresql+psycopg://...`
- `SECRET_KEY=<unique private secret>`
- `CORS_ALLOW_ORIGINS=https://<approved-domain>`
- `CSP_CONNECT_SRC=https://<approved-domain>`
- `RATE_LIMIT_BACKEND=redis`
- `REDIS_URL=rediss://<approved-tls-redis-host>/<database>`

Optional integrations remain fail-safe: Twilio SMS, data.gov.in/Agmarknet fallback, and monitoring webhook.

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

## Redis

Production must use a TLS `rediss://` URL. A Redis outage fails rate-limited authentication and public-order requests closed and makes readiness unavailable.
