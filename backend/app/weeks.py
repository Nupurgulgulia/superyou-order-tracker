"""Week bucketing: Monday to Sunday in IST (Asia/Kolkata, UTC+05:30, no DST)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30), name="IST")
UNASSIGNED = "Unassigned"


def to_ist_date(value) -> date | None:
    """Naive datetimes and dates are taken as already in IST.
    Timezone-aware datetimes are converted to IST before taking the date."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(IST)
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        if not value.strip():
            return None
        return to_ist_date(datetime.fromisoformat(value.strip()))
    raise TypeError(f"Cannot read a date from {value!r}")


def week_start(value) -> date | None:
    d = to_ist_date(value)
    if d is None:
        return None
    return d - timedelta(days=d.weekday())  # Monday


def week_key(value) -> str:
    """ISO date of the Monday that starts the IST week, or 'Unassigned'."""
    ws = week_start(value)
    return ws.isoformat() if ws else UNASSIGNED


def today_ist() -> date:
    return datetime.now(IST).date()
