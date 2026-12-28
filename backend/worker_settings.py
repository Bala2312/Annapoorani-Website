"""Non-secret settings for the Cloudflare API Worker (annapoorani-api).

These are baked into the Worker's deploy-time memory snapshot, so the app can
be imported (and its CPU-heavy start-up paid) at deploy time rather than on a
customer's request. Change a value here and redeploy; wrangler "vars" are not
read for these names.

Secrets (SECRET_KEY, MFA_ENCRYPTION_KEY, and later TWILIO_AUTH_TOKEN /
MONITORING_WEBHOOK_TOKEN) stay in Cloudflare secrets and are injected on the
first request: see SECRET_NAMES and backend/cloudflare_worker.py.
"""

SITE_ORIGIN = "https://annapoorani.bala-apps.workers.dev"

WORKER_VARS = {
    "APP_ENV": "production",
    "DEPLOYMENT_ENV": "production",
    "RATE_LIMIT_BACKEND": "postgres",
    "UPLOAD_STORAGE": "database",
    "PUBLIC_ORDERING_ENABLED": "true",
    "ORDER_CONFIRMATION_MODE": "manual",
    "PAYMENT_MODE": "manual",
    "CORS_ALLOW_ORIGINS": SITE_ORIGIN,
    "CSP_CONNECT_SRC": SITE_ORIGIN,
    "PUBLIC_APP_URL": SITE_ORIGIN,
    "EMAIL_FROM": "anulavanya2026@gmail.com",
    "SMS_PROVIDER": "",
    "ADMIN_MFA_REQUIRED": "false",
}

SECRET_NAMES = (
    "SECRET_KEY",
    "MFA_ENCRYPTION_KEY",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_PHONE_NUMBER",
    "MONITORING_WEBHOOK_URL",
    "MONITORING_WEBHOOK_TOKEN",
    "RAZORPAY_KEY_ID",
    "RAZORPAY_KEY_SECRET",
    "RAZORPAY_WEBHOOK_SECRET",
    "WHATSAPP_ACCESS_TOKEN",
    "WHATSAPP_PHONE_NUMBER_ID",
    "WHATSAPP_APP_SECRET",
    "WHATSAPP_VERIFY_TOKEN",
    "WHATSAPP_LIVE_TEMPLATE",
)
