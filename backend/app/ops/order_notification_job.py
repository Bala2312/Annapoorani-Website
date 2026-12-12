import sys

from app.db.session import SessionLocal
from app.ops.monitoring import report_message, report_operational_event
from app.services.order_notification_service import dispatch_due_order_notifications


def main() -> int:
    db = SessionLocal()
    try:
        result = dispatch_due_order_notifications(db)
    except Exception as exc:
        report_message(
            "Scheduled order notification retry job failed.",
            {"error_type": type(exc).__name__, "job": "order_notifications"},
        )
        print(f"Order notification retry failed ({type(exc).__name__}).", file=sys.stderr)
        return 1
    finally:
        db.close()

    report_operational_event(
        "Scheduled order notification retry job completed.",
        {key: str(value) for key, value in result.items()},
    )
    print(
        "Order notification retry "
        f"claimed={result['claimed']} sent={result['sent']} "
        f"retrying={result['retrying']} failed={result['failed']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
