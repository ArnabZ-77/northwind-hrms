"""The single source of "today" for every rule in the app.

Northwind is in India, so the business date is the date in Asia/Kolkata, not
the server's local date (Render runs in UTC; at 00:30 IST it is still the
previous day in UTC). Tests override `get_today` through FastAPI's dependency
overrides; demos can set HRMS_TODAY.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.config import get_settings

TZ = ZoneInfo("Asia/Kolkata")


def now() -> datetime:
    return datetime.now(TZ)


def get_today() -> date:
    override = get_settings().hrms_today
    return override or now().date()
