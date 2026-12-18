import os
from urllib.parse import urlsplit

from workers import WorkerEntrypoint
from workers import asgi

# Import the heavy libraries at module level so they are captured in the
# Worker's deploy-time memory snapshot instead of costing CPU on a request.
# (App modules still load on the first request because they read env vars.)
import fastapi  # noqa: E402,F401
import fastapi.routing  # noqa: E402,F401
import pydantic  # noqa: E402,F401
import sqlalchemy  # noqa: E402,F401
import sqlalchemy.orm  # noqa: E402,F401
import sqlalchemy.dialects.postgresql  # noqa: E402,F401
import starlette.middleware  # noqa: E402,F401
import jwt  # noqa: E402,F401
import alembic.script  # noqa: E402,F401
import alembic.runtime.migration  # noqa: E402,F401


_ENVIRONMENT_BINDINGS = (
    "APP_NAME",
    "APP_ENV",
    "DEPLOYMENT_ENV",
    "SECRET_KEY",
    "MFA_ENCRYPTION_KEY",
    "ALGORITHM",
    "ACCESS_TOKEN_EXPIRE_MINUTES",
    "CORS_ALLOW_ORIGINS",
    "CSP_CONNECT_SRC",
    "PUBLIC_APP_URL",
    "ADMIN_MFA_REQUIRED",
    "CUSTOMER_PASSWORD_RESET_TTL_MINUTES",
    "RATE_LIMIT_BACKEND",
    "PUBLIC_ORDER_RATE_LIMIT",
    "PUBLIC_ORDER_RATE_WINDOW_SECONDS",
    "AUTH_RATE_LIMIT",
    "OTP_RATE_LIMIT",
    "AUTH_RATE_WINDOW_SECONDS",
    "PUBLIC_ORDERING_ENABLED",
    "PAYMENT_MODE",
    "ORDER_CONFIRMATION_MODE",
    "BUSINESS_TIMEZONE",
    "SERVICE_DAY_CUTOFF",
    "BUSINESS_PHONE",
    "BUSINESS_EMAIL",
    "ADMIN_VERIFICATION_EMAIL",
    "ADMIN_VERIFICATION_PHONE",
    "SMS_PROVIDER",
    "TWILIO_ACCOUNT_SID",
    "TWILIO_AUTH_TOKEN",
    "TWILIO_PHONE_NUMBER",
    "EMAIL_FROM",
    "MONITORING_WEBHOOK_URL",
    "MONITORING_WEBHOOK_TOKEN",
)

_app = None


def _install_threadless_anyio_adapter() -> None:
    import anyio.to_thread

    async def run_sync_inline(
        function,
        *args,
        abandon_on_cancel=False,
        cancellable=None,
        limiter=None,
    ):
        return function(*args)

    anyio.to_thread.run_sync = run_sync_inline


def _configure_environment(env) -> None:
    os.environ["CLOUDFLARE_WORKERS"] = "true"
    for name in _ENVIRONMENT_BINDINGS:
        try:
            value = getattr(env, name)
        except AttributeError:
            continue
        if value is not None and str(value) not in {"", "undefined", "null"}:
            os.environ[name] = str(value)


def _load_app():
    global _app
    if _app is None:
        # Workers have no threads; FastAPI's synchronous handlers must run inline.
        _install_threadless_anyio_adapter()
        from app.main import app

        _app = app
    return _app



def _static_security_headers() -> dict[str, str]:
    """Security headers for HTML/CSS/JS served from the ASSETS binding.

    With ``run_worker_first`` the ``_headers`` file is not applied, and static
    pages never pass through FastAPI's middleware, so mirror the API's policy
    here (see ``_apply_security_headers`` in ``app/main.py``).
    """
    connect_sources = " ".join(
        ["'self'", *[item.strip() for item in os.environ.get("CSP_CONNECT_SRC", "").split(",") if item.strip()]]
    )
    directives = [
        "default-src 'self'",
        "base-uri 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "form-action 'self'",
        "script-src 'self' https://cdn.jsdelivr.net",
        "script-src-attr 'none'",
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com data:",
        "img-src 'self' data: https:",
        f"connect-src {connect_sources}",
    ]
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }
    if os.environ.get("DEPLOYMENT_ENV", "") in {"staging", "production"}:
        directives.append("upgrade-insecure-requests")
        headers["Strict-Transport-Security"] = "max-age=31536000"
    headers["Content-Security-Policy"] = "; ".join(directives)
    return headers


async def _fetch_static_asset(env, request):
    from js import Headers, Object, Response
    from pyodide.ffi import to_js

    # The SDK wraps the incoming request; ASSETS.fetch needs the underlying JS Request.
    asset = await env.ASSETS.fetch(getattr(request, "js_object", request))
    headers = Headers.new(asset.headers)
    for name, value in _static_security_headers().items():
        headers.set(name, value)
    init = to_js(
        {"status": asset.status, "statusText": asset.statusText, "headers": headers},
        dict_converter=Object.fromEntries,
    )
    return Response.new(asset.body, init)


async def _dispatch_order_notifications(env) -> None:
    """Best-effort delivery of queued order notifications; never fails the request."""
    try:
        from app.db.session import SessionLocal
        from app.services.order_notification_service import (
            dispatch_due_order_notifications_cloudflare,
        )

        db = SessionLocal()
        try:
            await dispatch_due_order_notifications_cloudflare(db, env)
        finally:
            db.close()
    except Exception as exc:  # the hourly cron retries anything left pending
        print(f"Order notification dispatch deferred: {type(exc).__name__}")


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        _configure_environment(self.env)
        path = urlsplit(str(request.url)).path
        is_backend_route = (
            path.startswith("/api/")
            or path in {
                "/api",
                "/health",
                "/health/live",
                "/health/ready",
                "/docs",
                "/redoc",
                "/openapi.json",
                "/favicon.ico",
            }
        )
        if not is_backend_route:
            return await _fetch_static_asset(self.env, request)
        from app.db.database import bind_hyperdrive, reset_hyperdrive

        token = bind_hyperdrive(self.env.HYPERDRIVE)
        try:
            response = await asgi.fetch(_load_app(), request, self.env, self.ctx)
            if str(request.method).upper() == "POST" and path.startswith("/api/orders"):
                # Send order emails/SMS right away instead of waiting for the cron.
                # This lets the cron run hourly, so Neon can sleep (free plan).
                await _dispatch_order_notifications(self.env)
            return response
        finally:
            reset_hyperdrive(token)

    async def scheduled(self, controller, env, ctx):
        _configure_environment(env)
        from app.db.database import bind_hyperdrive, reset_hyperdrive

        token = bind_hyperdrive(env.HYPERDRIVE)
        try:
            from app.db.session import SessionLocal
            from sqlalchemy import text
            from app.services.order_notification_service import (
                dispatch_due_order_notifications_cloudflare,
            )

            db = SessionLocal()
            try:
                db.execute(
                    text(
                        "DELETE FROM rate_limit_buckets "
                        "WHERE key_hash IN ("
                        "SELECT key_hash FROM rate_limit_buckets "
                        "WHERE updated_at < clock_timestamp() - INTERVAL '1 day' "
                        "ORDER BY updated_at LIMIT 1000)"
                    )
                )
                db.commit()
                await dispatch_due_order_notifications_cloudflare(db, env)
            finally:
                db.close()
        finally:
            reset_hyperdrive(token)
