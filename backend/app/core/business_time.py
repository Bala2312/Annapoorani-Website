from datetime import datetime, timedelta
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
