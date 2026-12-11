import argparse
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import gettempdir

from sqlalchemy.engine import URL, make_url

from app.core.config import APP_ENV, DATABASE_URL


def _sqlite_path(url: URL) -> Path:
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise RuntimeError("A file-backed SQLite database is required for this operation.")
    path = Path(url.database)
    return path.resolve() if path.is_absolute() else (Path.cwd() / path).resolve()


def _backup_sqlite(source: Path, destination: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(f"SQLite database does not exist: {source}")
    if destination.exists():
        raise FileExistsError(f"Backup already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sqlite3.connect(str(source)) as source_connection:
            with sqlite3.connect(str(destination)) as destination_connection:
                source_connection.backup(destination_connection)
        _verify_sqlite(destination)
    except sqlite3.Error as exc:
        if destination.exists():
            destination.unlink()
        raise RuntimeError("SQLite backup failed integrity verification.") from exc


def _verify_sqlite(path: Path) -> None:
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as connection:
        result = connection.execute("PRAGMA integrity_check").fetchone()
    if not result or result[0] != "ok":
        raise RuntimeError(f"SQLite integrity check failed for {path}.")


def _verify_postgres_backup(path: Path) -> None:
    result = subprocess.run(
        ["pg_restore", "--list", str(path)],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if not result.stdout.strip():
        raise RuntimeError("pg_restore found no archive contents in the PostgreSQL backup.")


def backup_database(output_dir: Path) -> Path:
    url = make_url(DATABASE_URL)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    if url.get_backend_name() == "sqlite":
        destination = output_dir / f"database-{timestamp}.sqlite3"
        _backup_sqlite(_sqlite_path(url), destination)
    elif url.get_backend_name() == "postgresql":
        destination = output_dir / f"database-{timestamp}.dump"
        if destination.exists():
            raise FileExistsError(f"Backup already exists: {destination}")
        environment = os.environ.copy()
        if url.password:
            environment["PGPASSWORD"] = url.password
        if url.query.get("sslmode"):
            environment["PGSSLMODE"] = str(url.query["sslmode"])
        command = [
            "pg_dump",
            "--no-password",
            "--format=custom",
            "--no-owner",
            "--no-acl",
            "--file",
            str(destination),
        ]
        if url.host:
            command.extend(["--host", url.host])
        if url.port:
            command.extend(["--port", str(url.port)])
        if url.username:
            command.extend(["--username", url.username])
        command.append(url.database or "")
        try:
            subprocess.run(command, env=environment, check=True)
            _verify_postgres_backup(destination)
        except (OSError, subprocess.SubprocessError, RuntimeError):
            if destination.exists():
                destination.unlink()
            raise
        if not destination.is_file() or destination.stat().st_size == 0:
            raise RuntimeError("pg_dump did not create a non-empty backup.")
    else:
        raise RuntimeError("Only SQLite and PostgreSQL backups are supported.")

    return destination


def prune_database_backups(
    output_dir: Path,
    retention_days: int,
    now: datetime | None = None,
) -> list[Path]:
    if retention_days < 1:
        raise ValueError("Backup retention must be at least one day.")
    root = output_dir.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Backup directory does not exist: {root}")
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    cutoff = current_time.astimezone(timezone.utc) - timedelta(days=retention_days)
    backup_name = re.compile(r"database-\d{8}T\d{6}Z\.(?:sqlite3|dump)\Z")
    removed = []

    for candidate in root.iterdir():
        if candidate.is_symlink() or not candidate.is_file() or not backup_name.fullmatch(candidate.name):
            continue
        modified_at = datetime.fromtimestamp(candidate.stat().st_mtime, timezone.utc)
        if modified_at < cutoff:
            candidate.unlink()
            removed.append(candidate)
    return removed


def restore_sqlite_backup(backup_path: Path, target_path: Path) -> Path:
    if APP_ENV != "test" or make_url(DATABASE_URL).get_backend_name() != "sqlite":
        raise RuntimeError("Restore is allowed only in test mode with a SQLite DATABASE_URL.")
    if not backup_path.is_file():
        raise FileNotFoundError(f"Backup does not exist: {backup_path}")

    temp_root = Path(gettempdir()).resolve()
    target = target_path.resolve()
    try:
        if os.path.commonpath((str(temp_root), str(target))) != str(temp_root):
            raise RuntimeError("Restore target must be inside the operating system temporary directory.")
    except ValueError as exc:
        raise RuntimeError("Restore target must be inside the operating system temporary directory.") from exc
    if target.exists():
        raise FileExistsError(f"Restore target already exists: {target}")

    _verify_sqlite(backup_path)
    _backup_sqlite(backup_path, target)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Create database backups; restore only to a disposable test SQLite file.")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--output-dir", type=Path, help="Directory for a timestamped backup.")
    actions.add_argument("--restore-sqlite", type=Path, help="SQLite backup to restore in test mode.")
    parser.add_argument("--target", type=Path, help="New restore target under the OS temporary directory.")
    parser.add_argument("--retention-days", type=int, help="Delete only recognized backups older than this many days.")
    arguments = parser.parse_args()

    try:
        if arguments.restore_sqlite:
            if arguments.target is None:
                parser.error("--target is required with --restore-sqlite.")
            restored = restore_sqlite_backup(arguments.restore_sqlite, arguments.target)
            print(f"Restored test database to {restored}")
        else:
            backup = backup_database(arguments.output_dir)
            print(f"Database backup created: {backup}")
            if arguments.retention_days is not None:
                removed = prune_database_backups(arguments.output_dir, arguments.retention_days)
                print(f"Expired backups removed: {len(removed)}")
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Database backup operation failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
