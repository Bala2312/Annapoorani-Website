import os
import sqlite3
import subprocess
import sys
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


def test_production_configuration_keeps_ordering_disabled_until_pricing_exists():
    backend_dir = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment.update({
        "APP_ENV": "production",
        "DEPLOYMENT_ENV": "production",
        "DATABASE_URL": "postgresql+psycopg:///validation",
        "SECRET_KEY": "a" * 40,
        "CORS_ALLOW_ORIGINS": "https://business.example",
        "ACCESS_TOKEN_EXPIRE_MINUTES": "15",
        "PUBLIC_ORDERING_ENABLED": "false",
        "SMS_PROVIDER": "",
        "DEVELOPMENT_OTP_EXPOSE": "false",
        "ALLOW_STAFF_REGISTRATION": "false",
        "ORDER_CONFIRMATION_MODE": "unconfigured",
        "PAYMENT_MODE": "unconfigured",
        "BUSINESS_CURRENCY": "",
    })
    disabled = subprocess.run(
        [sys.executable, "-c", "from app.core.config import PUBLIC_ORDERING_ENABLED; print(PUBLIC_ORDERING_ENABLED)"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert disabled.returncode == 0, disabled.stderr
    assert disabled.stdout.strip() == "False"

    environment["PUBLIC_ORDERING_ENABLED"] = "true"
    enabled = subprocess.run(
        [sys.executable, "-c", "from app.core.config import PUBLIC_ORDERING_ENABLED"],
        cwd=backend_dir,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert enabled.returncode != 0
    assert "dish prices, taxes, delivery fees" in enabled.stderr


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
