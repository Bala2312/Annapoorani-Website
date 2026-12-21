"""Cloudflare Python Worker for the API (annapoorani-api).

The public site is served by the small JavaScript Worker in edge/ (static files,
security headers, short caching of public menu data). It forwards /api/* and the
health routes here through a service binding.

Workers Free allows ~10 ms of CPU per request. Importing FastAPI, SQLAlchemy and
the app costs ~2 s, so it all happens at module level below: Python Workers run
module-level code once at deploy time and store the result in a memory snapshot,
so requests start with the app already built. Settings come from
worker_settings.py for that reason; only secrets are read per isolate.
"""
import os
import sys
from urllib.parse import urlsplit

from workers import WorkerEntrypoint
from workers import asgi

from worker_settings import SECRET_NAMES, WORKER_VARS

os.environ["CLOUDFLARE_WORKERS"] = "true"
os.environ["WORKER_SNAPSHOT"] = "1"
for _name, _value in WORKER_VARS.items():
    os.environ[_name] = _value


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


# Workers have no threads; FastAPI's synchronous handlers must run inline.
_install_threadless_anyio_adapter()

from app.main import app as _app  # noqa: E402  (captured in the snapshot)
from app.core import config as _config  # noqa: E402
from app.db.database import bind_hyperdrive, reset_hyperdrive  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.order_notification_service import (  # noqa: E402
    dispatch_due_order_notifications_cloudflare,
)
from app.services.payment_service import expire_unpaid_orders  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import configure_mappers  # noqa: E402

# Do SQLAlchemy's one-time set-up now, inside the snapshot, instead of on the
# first query of every new isolate (that cost ~600 ms of CPU per isolate).
configure_mappers()
try:  # load the pg8000 dialect (pg8000 is a Worker-only dependency)
    create_engine("postgresql+pg8000://snapshot:snapshot@localhost/snapshot").dispose()
except ModuleNotFoundError:
    pass

os.environ.pop("WORKER_SNAPSHOT", None)

_BACKEND_PATHS = {
    "/api",
    "/health",
    "/health/live",
    "/health/ready",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/favicon.ico",
}
_secrets_ready = False


def _usable(value) -> bool:
    return value is not None and str(value) not in {"", "undefined", "null"}


def _inject_secrets(env) -> None:
    """Load secrets into the already-imported app once per isolate, then validate."""
    global _secrets_ready
    if _secrets_ready:
        return
    for name in SECRET_NAMES:
        value = getattr(env, name, None)
        if not _usable(value):
            continue
        value = str(value)
        os.environ[name] = value
        # Modules did `from app.core.config import NAME` at snapshot time; update
        # every copy of the empty snapshot value.
        for module_name, module in list(sys.modules.items()):
            if module is None or not (module_name == "app" or module_name.startswith("app.")):
                continue
            if name in getattr(module, "__dict__", {}) and module.__dict__[name] in ("", None):
                setattr(module, name, value)
    if _config.APP_ENV in {"production", "staging"}:
        _config.validate_runtime_configuration()
    _secrets_ready = True


async def _dispatch_order_notifications(env) -> None:
    """Best-effort delivery of queued order notifications; never fails the request."""
    try:
        db = SessionLocal()
        try:
            await dispatch_due_order_notifications_cloudflare(db, env)
        finally:
            db.close()
    except Exception as exc:  # the hourly cron retries anything left pending
        print(f"Order notification dispatch deferred: {type(exc).__name__}")


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        _inject_secrets(self.env)
        path = urlsplit(str(request.url)).path
        if not (path.startswith("/api/") or path in _BACKEND_PATHS):
            from js import Response

            return Response.new("Not found", status=404)
        token = bind_hyperdrive(self.env.HYPERDRIVE)
        try:
            response = await asgi.fetch(_app, request, self.env, self.ctx)
            if str(request.method).upper() == "POST" and path.startswith(("/api/orders", "/api/payments")):
                # Send order emails/SMS right away instead of waiting for the cron.
                await _dispatch_order_notifications(self.env)
            return response
        finally:
            reset_hyperdrive(token)

    async def scheduled(self, controller, env, ctx):
        _inject_secrets(env)
        token = bind_hyperdrive(env.HYPERDRIVE)
        try:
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
                expire_unpaid_orders(db)
                await dispatch_due_order_notifications_cloudflare(db, env)
            finally:
                db.close()
        finally:
            reset_hyperdrive(token)
