"""Cloudflare Python Worker for the API (annapoorani-api).

The public site is served by the small JavaScript Worker in edge/ (static files,
security headers, short caching of public menu data). It forwards /api/* and the health
routes to the KitchenApi Durable Object below.

Why a Durable Object: on Workers Free an ordinary Worker request gets 10 ms of
CPU, which most requests to this app exceed; Cloudflare then resets the Worker
and every page open at that moment fails. A Durable Object request gets 30 s on
the same free plan. There is exactly one object ("main"), so its running time
(at most 86,400 s x 0.128 GB, about 11,100 GB-s a day) stays inside the free
13,000 GB-s a day. Do not add a second always-busy object. It stores nothing:
all data stays in Postgres.

Importing FastAPI, SQLAlchemy and the app costs ~2 s, so it all happens at
module level below: Python Workers run
module-level code once at deploy time and store the result in a memory snapshot,
so requests start with the app already built. Settings come from
worker_settings.py for that reason; only secrets are read per isolate.
"""
import os
import sys
from urllib.parse import urlsplit

from workers import DurableObject, WorkerEntrypoint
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



def _remove_sqlalchemy_first_connect_lock() -> None:
    """Stop two requests arriving on a fresh start from freezing the API.

    SQLAlchemy holds a threading.Lock while the first connection asks Postgres
    for its version. Here that query suspends the request, so a second request
    can reach the same lock on the same (only) thread, where waiting for it never
    ends: it burns CPU until Cloudflare resets the API and every open request
    fails. Without the lock the second request just repeats the harmless set-up.
    """
    from contextlib import nullcontext

    from sqlalchemy.event.attr import _CompoundListener

    # Named differently in the deployed 2.0.59 and the 2.0.35 used by the tests.
    for name in ("_get_exec_once_mutex", "_memoized_attr__exec_once_mutex"):
        if hasattr(_CompoundListener, name):
            setattr(_CompoundListener, name, lambda self: nullcontext())
            return
    raise RuntimeError("SQLAlchemy changed its first-connect lock; review this workaround.")


_remove_sqlalchemy_first_connect_lock()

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
    except Exception as exc:  # the hourly job retries anything left pending
        print(f"Order notification dispatch deferred: {type(exc).__name__}")


async def _app_with_client_ip(scope, receive, send):
    """Give the app the visitor's address; the Workers ASGI adapter leaves it out.

    Without it every customer shares one rate-limit allowance. The edge Worker
    always overwrites this header, and this Worker has no public URL.
    """
    if scope["type"] == "http" and not scope.get("client"):
        address = dict(scope["headers"]).get(b"x-visitor-ip", b"").decode("latin-1").strip()
        if address:
            scope = {**scope, "client": (address, 0)}
    await _app(scope, receive, send)


async def _serve(request, env, ctx):
    _inject_secrets(env)
    path = urlsplit(str(request.url)).path
    if not (path.startswith("/api/") or path in _BACKEND_PATHS):
        from js import Response

        return Response.new("Not found", status=404)
    token = bind_hyperdrive(env.HYPERDRIVE)
    try:
        response = await asgi.fetch(_app_with_client_ip, request, env, ctx)
        if str(request.method).upper() == "POST" and path.startswith(("/api/orders", "/api/payments", "/api/whatsapp")):
            # Send order emails/SMS right away instead of waiting for the hourly job.
            await _dispatch_order_notifications(env)
        return response
    finally:
        reset_hyperdrive(token)


async def _hourly_jobs(env) -> None:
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


class KitchenApi(DurableObject):
    """The whole API, run where the free plan allows 30 s of CPU per request."""

    async def fetch(self, request):
        return await _serve(request, self.env, self.ctx)


class Default(WorkerEntrypoint):
    """Direct access without the Durable Object (10 ms CPU on Workers Free).

    Runs the hourly job, and keeps an older edge Worker working while the two
    are being deployed or if the site has to be rolled back.
    """

    async def fetch(self, request):
        return await _serve(request, self.env, self.ctx)

    async def scheduled(self, controller, env, ctx):
        await _hourly_jobs(self.env)  # the runtime passes env as None here
