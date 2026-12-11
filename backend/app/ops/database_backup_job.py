import sys
import subprocess
from pathlib import Path

from app.core.config import DATABASE_BACKUP_DIR, DATABASE_BACKUP_RETENTION_DAYS
from app.ops.database_backup import backup_database, prune_database_backups
from app.ops.monitoring import report_message, report_operational_event


def run_configured_backup_job() -> tuple[Path, list[Path]]:
    if not DATABASE_BACKUP_DIR:
        raise RuntimeError("Set DATABASE_BACKUP_DIR to a private backup destination before scheduling backups.")
    if DATABASE_BACKUP_RETENTION_DAYS is None:
        raise RuntimeError("Set DATABASE_BACKUP_RETENTION_DAYS to an owner-approved retention period.")

    output_dir = Path(DATABASE_BACKUP_DIR)
    backup = backup_database(output_dir)
    removed = prune_database_backups(output_dir, DATABASE_BACKUP_RETENTION_DAYS)
    return backup, removed


def main() -> int:
    try:
        backup, removed = run_configured_backup_job()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        report_message(
            "Scheduled database backup failed.",
            {"error_type": type(exc).__name__, "job": "database_backup"},
        )
        print(f"Scheduled database backup failed: {exc}", file=sys.stderr)
        return 1
    report_operational_event(
        "Scheduled database backup completed.",
        {"backup_file": backup.name, "expired_backups_removed": str(len(removed))},
    )
    print(f"Database backup created: {backup}")
    print(f"Expired backups removed: {len(removed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
