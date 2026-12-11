import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
from sqlalchemy.engine import URL, make_url
from psycopg import sql

_RESTORE_DATABASE_PREFIX = "annapoorani_restore_test_"


def validate_disposable_target(database_url: str, app_env: str, explicitly_approved: str) -> URL:
    if app_env != "test" or explicitly_approved.strip().lower() != "true":
        raise RuntimeError("PostgreSQL restore requires APP_ENV=test and ALLOW_DISPOSABLE_POSTGRES_RESTORE=true.")
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise RuntimeError("The disposable restore target must be PostgreSQL.")
    if set(url.query) - {"sslmode"}:
        raise RuntimeError("The disposable restore URL may contain only an sslmode option.")
    if url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("PostgreSQL restore is restricted to a loopback host.")
    database_suffix = url.database[len(_RESTORE_DATABASE_PREFIX):] if url.database else ""
    if not url.database or not url.database.startswith(_RESTORE_DATABASE_PREFIX) or not re.fullmatch(
        r"[a-z0-9_]{1,30}", database_suffix
    ):
        raise RuntimeError("The target database must use the annapoorani_restore_test_<suffix> name.")
    return url


def _postgres_environment(url: URL) -> dict[str, str]:
    environment = os.environ.copy()
    if url.password:
        environment["PGPASSWORD"] = url.password
    if url.query.get("sslmode"):
        environment["PGSSLMODE"] = str(url.query["sslmode"])
    return environment


def _connect_url(url: URL, database: str) -> str:
    return url.set(drivername="postgresql", database=database).render_as_string(hide_password=False)


def _database_exists(url: URL) -> bool:
    admin_url = _connect_url(url, "postgres")
    with psycopg.connect(admin_url, autocommit=True) as connection:
        return connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s",
            (url.database,),
        ).fetchone() is not None


def _create_database(url: URL) -> None:
    admin_url = _connect_url(url, "postgres")
    with psycopg.connect(admin_url, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(url.database)))


def _drop_database(url: URL) -> None:
    admin_url = _connect_url(url, "postgres")
    with psycopg.connect(admin_url, autocommit=True) as connection:
        connection.execute(
            sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(url.database))
        )


def restore_postgres_backup_to_new_test_database(
    backup_path: Path,
    database_url: str,
    app_env: str,
    explicitly_approved: str,
) -> str:
    url = validate_disposable_target(database_url, app_env, explicitly_approved)
    if not backup_path.is_file():
        raise FileNotFoundError(f"PostgreSQL backup does not exist: {backup_path}")
    subprocess.run(
        ["pg_restore", "--list", str(backup_path)],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if _database_exists(url):
        raise FileExistsError("The disposable restore database already exists; choose a fresh unique name.")

    _create_database(url)
    command = [
        "pg_restore",
        "--no-password",
        "--exit-on-error",
        "--single-transaction",
        "--no-owner",
        "--no-acl",
        "--dbname",
        url.database,
        "--host",
        url.host,
        "--port",
        str(url.port or 5432),
    ]
    if url.username:
        command.extend(["--username", url.username])
    command.append(str(backup_path))

    try:
        subprocess.run(
            command,
            env=_postgres_environment(url),
            check=True,
            capture_output=True,
            text=True,
            timeout=600,
        )
        with psycopg.connect(_connect_url(url, url.database)) as connection:
            row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
            if not row:
                raise RuntimeError("Restored database has no Alembic revision record.")
    except Exception as exc:
        try:
            _drop_database(url)
        except psycopg.Error as cleanup_error:
            raise RuntimeError(
                "Disposable restore failed and its isolated test database could not be removed."
            ) from cleanup_error
        raise RuntimeError(
            f"Disposable PostgreSQL restore failed; the created test database was removed ({type(exc).__name__})."
        ) from exc

    return url.database


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Restore a PostgreSQL backup to a new, loopback-only disposable test database."
    )
    parser.add_argument("backup", type=Path, help="Custom-format pg_dump archive.")
    arguments = parser.parse_args()
    try:
        database_name = restore_postgres_backup_to_new_test_database(
            arguments.backup,
            os.getenv("POSTGRES_TEST_RESTORE_URL", ""),
            os.getenv("APP_ENV", ""),
            os.getenv("ALLOW_DISPOSABLE_POSTGRES_RESTORE", ""),
        )
    except (OSError, RuntimeError, subprocess.SubprocessError, psycopg.Error) as exc:
        print(f"PostgreSQL test restore failed: {exc}", file=sys.stderr)
        return 1
    print(f"Restored disposable PostgreSQL test database: {database_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
