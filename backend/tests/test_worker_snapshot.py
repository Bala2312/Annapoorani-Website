"""The Cloudflare entry must import the whole app without secrets (deploy-time
snapshot), then accept secrets on the first request and validate them."""
import os
import subprocess
import sys
import textwrap
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]

SCRIPT = textwrap.dedent(
    """
    import sys, types
    workers = types.ModuleType("workers")
    class WorkerEntrypoint:  # stand-in for the Cloudflare SDK
        pass
    workers.WorkerEntrypoint = WorkerEntrypoint
    workers.DurableObject = type("DurableObject", (), {})
    workers.asgi = types.SimpleNamespace(fetch=None)
    sys.modules["workers"] = workers

    import cloudflare_worker as cw
    from app.core import config, security, mfa
    assert cw._app is not None
    assert config.APP_ENV == "production" and config.CLOUDFLARE_WORKERS
    assert security.SECRET_KEY == ""  # nothing secret in the snapshot

    class Env:
        SECRET_KEY = "s" * 48
        MFA_ENCRYPTION_KEY = "m" * 48
    cw._inject_secrets(Env())
    assert security.SECRET_KEY == "s" * 48
    assert mfa.MFA_ENCRYPTION_KEY == "m" * 48
    token = security.create_access_token("someone")
    assert security.decode_access_token(token)["sub"] == "someone" if hasattr(security, "decode_access_token") else True

    # The free plan's 10 ms limit applies to Default, so the API must be offered
    # as a Durable Object too, and the app must see each visitor's own address.
    assert issubclass(cw.KitchenApi, workers.DurableObject)
    import asyncio
    seen = {}
    async def probe(scope, receive, send):
        seen.update(scope)
    real_app, cw._app = cw._app, probe
    asyncio.run(cw._app_with_client_ip(
        {"type": "http", "headers": [(b"x-visitor-ip", b"1.2.3.4")]}, None, None))
    assert seen["client"] == ("1.2.3.4", 0)
    cw._app = real_app

    # Two requests on a fresh start: the second connects while the first is
    # suspended in the middle of SQLAlchemy's first-connection set-up, on the
    # same thread. If the lock is back, this hangs and the subprocess times out.
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool
    engine = create_engine("sqlite://", poolclass=NullPool)
    initialize = engine.dialect.initialize
    second_request = []
    def initialize_while_another_request_connects(connection):
        if not second_request:
            second_request.append(True)
            engine.connect().close()
        initialize(connection)
    engine.dialect.initialize = initialize_while_another_request_connects
    engine.connect().close()
    assert second_request
    # Cloudflare calls scheduled() with env=None; the bindings are on self.env.
    used = []
    async def record_env(env):
        used.append(env)
    real_jobs, cw._hourly_jobs = cw._hourly_jobs, record_env
    entry = cw.Default()
    entry.env = "bindings"
    asyncio.run(entry.scheduled(None, None, None))
    assert used == ["bindings"]
    cw._hourly_jobs = real_jobs
    print("CONCURRENT-START-OK")

    cw._secrets_ready = False
    class Weak:
        SECRET_KEY = ""
        MFA_ENCRYPTION_KEY = ""
    # a fresh isolate without secrets must refuse to serve
    for mod in (config, security, mfa):
        for name in ("SECRET_KEY", "MFA_ENCRYPTION_KEY"):
            if name in mod.__dict__:
                setattr(mod, name, "")
    try:
        cw._inject_secrets(Weak())
    except RuntimeError:
        print("REFUSED-WITHOUT-SECRETS")
    print("SNAPSHOT-OK")
    """
)


def test_worker_imports_without_secrets_and_injects_them():
    env = {k: v for k, v in os.environ.items() if k not in {"DATABASE_URL", "SECRET_KEY", "MFA_ENCRYPTION_KEY", "APP_ENV", "DEPLOYMENT_ENV"}}
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=BACKEND,
        env={**env, "PYTHONPATH": str(BACKEND)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "CONCURRENT-START-OK" in result.stdout
    assert "SNAPSHOT-OK" in result.stdout
    assert "REFUSED-WITHOUT-SECRETS" in result.stdout
