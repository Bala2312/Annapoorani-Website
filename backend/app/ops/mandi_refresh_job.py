import sys

from app.db.session import SessionLocal
from app.ops.monitoring import report_message, report_operational_event
from app.services.mandi_price_service import MandiPriceService


def main() -> int:
    db = SessionLocal()
    try:
        result = MandiPriceService.refresh(db)
    except Exception as exc:
        report_message(
            "Scheduled Tamil Nadu mandi price refresh failed.",
            {"error_type": type(exc).__name__, "job": "mandi_refresh"},
        )
        print(f"Mandi price refresh failed ({type(exc).__name__}).", file=sys.stderr)
        return 1
    finally:
        db.close()

    report_operational_event(
        "Scheduled Tamil Nadu mandi price refresh completed.",
        {
            "reporting_date": str(result.get("reporting_date") or ""),
            "record_count": str(result.get("record_count", 0)),
            "commodity_count": str(result.get("commodity_count", 0)),
            "source": str(result.get("source") or ""),
        },
    )
    print(
        "Mandi price refresh "
        f"status={result.get('status')} "
        f"reporting_date={result.get('reporting_date')} "
        f"records={result.get('record_count', 0)} "
        f"commodities={result.get('commodity_count', 0)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
