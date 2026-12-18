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
        timeout=180,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "SNAPSHOT-OK" in result.stdout
    assert "REFUSED-WITHOUT-SECRETS" in result.stdout
