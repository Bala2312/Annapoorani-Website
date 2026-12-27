from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.config import BUSINESS_TIMEZONE, SERVICE_DAY_CUTOFF

_BUSINESS_ZONE = ZoneInfo(BUSINESS_TIMEZONE)


def business_now() -> datetime:
    return datetime.now(_BUSINESS_ZONE)


def business_service_date(now: datetime | None = None):
    local_now = now or business_now()
    if local_now.tzinfo is None:
        local_now = local_now.replace(tzinfo=_BUSINESS_ZONE)
    else:
        local_now = local_now.astimezone(_BUSINESS_ZONE)

    hours, minutes = (int(value) for value in SERVICE_DAY_CUTOFF.split(":"))
    return (local_now - timedelta(hours=hours, minutes=minutes)).date()


def iso_utc(value: datetime | None) -> str | None:
    """ISO text with an explicit offset. Naive columns hold UTC; without the
    offset browsers read them as local time (5 h 30 min early in India)."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def business_day(value: datetime) -> str:
    """Calendar day (YYYY-MM-DD) of a stored UTC time in the business timezone."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(_BUSINESS_ZONE).date().isoformat()
