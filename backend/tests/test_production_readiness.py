import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import validate_test_startup


def test_test_startup_refuses_production_and_non_sqlite_databases():
    with pytest.raises(RuntimeError, match="prohibited"):
        validate_test_startup("test", "production", "sqlite:///safe.db", True)
    with pytest.raises(RuntimeError, match="SQLite"):
        validate_test_startup("test", "test", "postgresql://user:pass@localhost/db", True)
    with pytest.raises(RuntimeError, match=r"\*_test\.db"):
        validate_test_startup("test", "test", "sqlite:///production.db", True)
    with pytest.raises(RuntimeError, match="ALLOW_TEST_DATABASE_RESET"):
        validate_test_startup("test", "test", "sqlite:///safe_test.db", False)


def test_production_configuration_allows_explicit_safe_ordering_opt_in():
    backend_dir = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment.update({
        "APP_ENV": "production",
        "DEPLOYMENT_ENV": "production",
        "DATABASE_URL": "postgresql+psycopg:///validation",
        "SECRET_KEY": "a" * 40,
        "MFA_ENCRYPTION_KEY": "b" * 40,
        "CORS_ALLOW_ORIGINS": "https://business.example",
        "ACCESS_TOKEN_EXPIRE_MINUTES": "15",
        "PUBLIC_ORDERING_ENABLED": "false",
        "SMS_PROVIDER": "",
        "DEVELOPMENT_OTP_EXPOSE": "false",
        "ALLOW_STAFF_REGISTRATION": "false",
        "ORDER_CONFIRMATION_MODE": "unconfigured",
        "PAYMENT_MODE": "unconfigured",
        "BUSINESS_CURRENCY": "",
        "RATE_LIMIT_BACKEND": "redis",
        "REDIS_URL": "rediss://localhost:6379/0",
    })
    disabled = subprocess.run(
        [sys.executable, "-c", "from app.core.config import PUBLIC_ORDERING_ENABLED; from app.core.security import SESSION_COOKIE_SECURE; print(PUBLIC_ORDERING_ENABLED, SESSION_COOKIE_SECURE)"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert disabled.returncode == 0, disabled.stderr
    assert disabled.stdout.strip() == "False True"

    environment["PUBLIC_ORDERING_ENABLED"] = "true"
    environment["PAYMENT_MODE"] = "manual"
    environment["ORDER_CONFIRMATION_MODE"] = "manual"
    enabled = subprocess.run(
        [sys.executable, "-c", "from app.core.config import PUBLIC_ORDERING_ENABLED, public_ordering_is_enabled; print(PUBLIC_ORDERING_ENABLED, public_ordering_is_enabled({'public_ordering_enabled': True, 'payment_mode': 'manual', 'order_confirmation_mode': 'manual'}))"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert enabled.returncode == 0, enabled.stderr
    assert enabled.stdout.strip() == "True True"


def test_public_ordering_requires_manual_modes_and_deployment_opt_in(monkeypatch):
    from app.core import config

    monkeypatch.setattr(config, "APP_ENV", "production")
    monkeypatch.setattr(config, "PUBLIC_ORDERING_ENABLED", True)
    assert not config.public_ordering_is_enabled({})
    operational = {
        "public_ordering_enabled": True,
        "payment_mode": "manual",
        "order_confirmation_mode": "manual",
    }
    assert config.public_ordering_is_enabled(operational)
    assert not config.public_ordering_is_enabled({**operational, "payment_mode": "online"})
    assert not config.public_ordering_is_enabled({**operational, "order_confirmation_mode": "automatic"})
    monkeypatch.setattr(config, "PUBLIC_ORDERING_ENABLED", False)
    assert not config.public_ordering_is_enabled(operational)


def test_public_ordering_settings_and_submission_share_deployment_gate(db, client, monkeypatch):
    from app.api import settings as settings_api
    from app.core import config
    from app.models.business_config import BusinessSetting

    db.add(BusinessSetting(
        key="operational",
        value='{"public_ordering_enabled": true, "payment_mode": "manual", "order_confirmation_mode": "manual"}',
    ))
    db.commit()
    monkeypatch.setattr(config, "PUBLIC_ORDERING_ENABLED", False)
    monkeypatch.setattr(settings_api, "PUBLIC_ORDERING_ENABLED", False)

    public = client.get("/api/settings/public")
    assert public.status_code == 200
    assert public.json()["public_ordering_enabled"] is False
    blocked = client.post("/api/orders/public", json={
        "daily_menu_id": 1,
        "customer_name": "Test Customer",
        "customer_phone": "+919876543210",
        "policy_accepted": True,
        "items": [{"dish_id": 1, "quantity": 1}],
    })
    assert blocked.status_code == 503


def test_database_initialization_never_drops_or_creates_production_tables(monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "APP_ENV", "production")

    def fail_if_called(*args, **kwargs):
        raise AssertionError(f"Production startup must not create or drop tables: {args!r} {kwargs!r}")

    monkeypatch.setattr(main.Base.metadata, "drop_all", fail_if_called)
    monkeypatch.setattr(main.Base.metadata, "create_all", fail_if_called)
    main.initialize_database()


def test_development_sqlite_initialization_is_additive(monkeypatch):
    import app.main as main

    calls = []
    monkeypatch.setattr(main, "APP_ENV", "development")
    monkeypatch.setattr(main, "DATABASE_URL", "sqlite:///development.db")
    def record_drop(**kwargs):
        calls.append(("drop", kwargs.get("bind")))

    def record_create(**kwargs):
        calls.append(("create", kwargs.get("bind")))

    monkeypatch.setattr(main.Base.metadata, "drop_all", record_drop)
    monkeypatch.setattr(main.Base.metadata, "create_all", record_create)

    main.initialize_database()

    assert calls == [("create", main.engine)]


def test_liveness_is_independent_from_database_readiness(monkeypatch):
    import app.main as main
    from fastapi import Response

    def database_unavailable():
        raise SQLAlchemyError("unavailable")

    monkeypatch.setattr(main.engine, "connect", database_unavailable)
    live = main.liveness_check()
    response = Response()
    ready = main.readiness_check(response)

    assert live["status"] == "ok"
    assert response.status_code == 503
    assert ready["database"] == "unavailable"
    assert ready["migration_status"] == "unavailable"


def test_deployable_readiness_fails_when_database_revision_is_behind(monkeypatch):
    import app.main as main
    from fastapi import Response

    monkeypatch.setattr(main, "DEPLOYMENT_ENV", "production")
    monkeypatch.setattr(main, "_database_status", lambda: "connected")
    monkeypatch.setattr(main, "_migration_revision_status", lambda: ("behind", "old", "new"))
    monkeypatch.setattr(main, "rate_limit_backend_status", lambda: ("redis", "connected"))

    response = Response()
    payload = main.readiness_check(response)

    assert response.status_code == 503
    assert payload["migration_status"] == "behind"
    assert payload["current_revision"] == "old"
    assert payload["head_revision"] == "new"


def test_deployable_readiness_fails_when_migrations_are_missing(monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "DEPLOYMENT_ENV", "production")

    status, current_revision, head_revision = main._migration_revision_status()

    assert status == "missing"
    assert current_revision is None
    assert head_revision


def test_deployable_readiness_fails_when_redis_is_unavailable(monkeypatch):
    import app.main as main
    from fastapi import Response

    monkeypatch.setattr(main, "DEPLOYMENT_ENV", "production")
    monkeypatch.setattr(main, "_database_status", lambda: "connected")
    monkeypatch.setattr(main, "_migration_revision_status", lambda: ("current", "head", "head"))
    monkeypatch.setattr(main, "rate_limit_backend_status", lambda: ("redis", "unavailable"))

    response = Response()
    payload = main.readiness_check(response)

    assert response.status_code == 503
    assert payload["rate_limit_status"] == "unavailable"


def test_security_headers_and_favicon_routes(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "script-src 'self' https://cdn.jsdelivr.net" in response.headers["Content-Security-Policy"]
    assert "script-src-attr 'none'" in response.headers["Content-Security-Policy"]
    assert "'unsafe-inline'" not in response.headers["Content-Security-Policy"].split("script-src", 1)[1].split(";", 1)[0]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert '/favicon.svg' in response.text

    favicon = client.get("/favicon.svg")
    assert favicon.status_code == 200
    assert favicon.headers["content-type"].startswith("image/svg+xml")
    legacy_favicon = client.get("/favicon.ico", follow_redirects=False)
    assert legacy_favicon.status_code == 307
    assert legacy_favicon.headers["location"] == "/favicon.svg"


def test_deployable_security_headers_include_hsts(monkeypatch):
    import app.main as main
    from fastapi import Response

    monkeypatch.setattr(main, "DEPLOYMENT_ENV", "production")
    response = Response()

    main._apply_security_headers(response, "request-id")

    assert response.headers["Strict-Transport-Security"] == "max-age=31536000"
    assert response.headers["X-Request-ID"] == "request-id"


def test_deployable_configuration_requires_tls_redis_rate_limiting():
    backend_dir = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment.update({
        "APP_ENV": "production",
        "DEPLOYMENT_ENV": "production",
        "DATABASE_URL": "postgresql+psycopg:///validation",
        "SECRET_KEY": "a" * 40,
        "MFA_ENCRYPTION_KEY": "b" * 40,
        "CORS_ALLOW_ORIGINS": "https://business.example",
        "RATE_LIMIT_BACKEND": "memory",
        "REDIS_URL": "",
        "PUBLIC_ORDERING_ENABLED": "false",
        "SMS_PROVIDER": "",
        "DEVELOPMENT_OTP_EXPOSE": "false",
    })
    result = subprocess.run(
        [sys.executable, "-c", "from app.core.config import RATE_LIMIT_BACKEND"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Redis-backed distributed rate limiting" in result.stderr


def test_cloudflare_workers_accept_postgres_rate_limiting_without_static_database_url():
    backend_dir = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment.update({
        "APP_ENV": "staging",
        "DEPLOYMENT_ENV": "staging",
        "CLOUDFLARE_WORKERS": "true",
        "DATABASE_URL": "",
        "SECRET_KEY": "a" * 40,
        "MFA_ENCRYPTION_KEY": "b" * 40,
        "CORS_ALLOW_ORIGINS": "https://preview.example",
        "PUBLIC_APP_URL": "https://preview.example",
        "RATE_LIMIT_BACKEND": "postgres",
        "PUBLIC_ORDERING_ENABLED": "false",
        "SMS_PROVIDER": "",
        "DEVELOPMENT_OTP_EXPOSE": "false",
    })
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from app.core.config import DATABASE_URL, RATE_LIMIT_BACKEND; "
            "print(DATABASE_URL, RATE_LIMIT_BACKEND)",
        ],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "postgres"


def test_redis_rate_limiter_uses_an_atomic_script_and_hashes_client_identity():
    from app.core.rate_limit import RedisSlidingWindowLimiter

    class FakeRedis:
        def __init__(self):
            self.results = [(1, 0), (0, 3)]
            self.calls = []

        def eval(self, *args):
            self.calls.append(args)
            return self.results.pop(0)

    client = FakeRedis()
    limiter = RedisSlidingWindowLimiter(1, 30, "public-order", client=client)

    assert limiter.check("192.0.2.10") is None
    assert limiter.check("192.0.2.10") == 3
    assert len(client.calls) == 2
    assert client.calls[0][0] == client.calls[1][0]
    assert client.calls[0][2].startswith("annapoorani:rate:public-order:")
    assert "192.0.2.10" not in client.calls[0][2]
    assert "redis.call('TIME')" in client.calls[0][0]


def test_redis_rate_limiter_fails_closed_when_backend_is_unavailable():
    from redis.exceptions import ConnectionError as RedisConnectionError

    from app.core.rate_limit import RateLimitBackendUnavailable, RedisSlidingWindowLimiter

    class OfflineRedis:
        def eval(self, *args):
            raise RedisConnectionError("offline")

    limiter = RedisSlidingWindowLimiter(5, 60, "login", client=OfflineRedis())
    with pytest.raises(RateLimitBackendUnavailable):
        limiter.check("user")


def test_monitoring_provider_interface_receives_errors_without_raw_error_logging(monkeypatch, caplog):
    from app.ops import monitoring

    class FakeProvider:
        def __init__(self):
            self.errors = []

        def capture_exception(self, error, context):
            self.errors.append((error, dict(context)))

        def capture_message(self, message, context):
            pass

    provider = FakeProvider()
    monkeypatch.setattr(monitoring, "_provider", provider)
    monitoring.report_exception(ValueError("sensitive exception detail"), {
        "request_id": "test-id",
        "method": "POST",
        "path": "/api/orders",
    })

    assert len(provider.errors) == 1
    assert provider.errors[0][1]["request_id"] == "test-id"
    assert "sensitive exception detail" not in caplog.text


def test_monitoring_provider_failure_is_logged_and_does_not_mask_request_error(monkeypatch, caplog):
    from app.ops import monitoring

    class BrokenProvider:
        def capture_exception(self, error, context):
            raise RuntimeError("provider unavailable")

        def capture_message(self, message, context):
            raise RuntimeError("provider unavailable")

    monkeypatch.setattr(monitoring, "_provider", BrokenProvider())
    monitoring.report_exception(ValueError("request failure"), {})

    assert "monitoring_provider_failed" in caplog.text


def test_sqlite_backup_restores_only_to_disposable_test_database(tmp_path):
    from app.ops.database_backup import _backup_sqlite, restore_sqlite_backup

    source = tmp_path / "source.sqlite3"
    backup = tmp_path / "backup.sqlite3"
    target = tmp_path / "restored.sqlite3"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        connection.execute("INSERT INTO sample (value) VALUES ('preserved')")

    _backup_sqlite(source, backup)
    restored = restore_sqlite_backup(backup, target)

    assert restored == target.resolve()
    with sqlite3.connect(restored) as connection:
        assert connection.execute("SELECT value FROM sample").fetchone()[0] == "preserved"


def test_sqlite_restore_refuses_existing_target(tmp_path):
    from app.ops.database_backup import restore_sqlite_backup

    backup = tmp_path / "backup.sqlite3"
    target = tmp_path / "existing.sqlite3"
    with sqlite3.connect(backup) as connection:
        connection.execute("CREATE TABLE sample (value TEXT)")
    target.touch()

    with pytest.raises(FileExistsError):
        restore_sqlite_backup(backup, target)


def test_backup_retention_removes_only_expired_database_archives(tmp_path):
    from app.ops.database_backup import prune_database_backups

    now = datetime(2026, 12, 10, tzinfo=timezone.utc)
    old_backup = tmp_path / "database-20261001T010000Z.sqlite3"
    recent_backup = tmp_path / "database-20261209T010000Z.dump"
    unrelated = tmp_path / "database-not-a-backup.sqlite3"
    for path in (old_backup, recent_backup, unrelated):
        path.write_text("archive")
    old_timestamp = (now - timedelta(days=70)).timestamp()
    os.utime(old_backup, (old_timestamp, old_timestamp))

    removed = prune_database_backups(tmp_path, 30, now=now)

    assert removed == [old_backup]
    assert recent_backup.is_file()
    assert unrelated.is_file()


def test_postgres_restore_target_must_be_explicitly_disposable_and_local():
    from app.ops.postgres_test_restore import validate_disposable_target

    valid = validate_disposable_target(
        "postgresql://localhost/annapoorani_restore_test_run1",
        "test",
        "true",
    )
    assert valid.database == "annapoorani_restore_test_run1"

    for url, env, approval in (
        ("postgresql://localhost/annapoorani_restore_test_run2", "production", "true"),
        ("postgresql://db.example.com/annapoorani_restore_test_run2", "test", "true"),
        ("postgresql://localhost/application", "test", "true"),
        ("postgresql://localhost/annapoorani_restore_test_run2?host=remote.example.com", "test", "true"),
        ("postgresql://localhost/annapoorani_restore_test_run2", "test", ""),
    ):
        with pytest.raises(RuntimeError):
            validate_disposable_target(url, env, approval)
