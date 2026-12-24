"""Leave rules as plain functions. No database, no LLM, no clock.

Available = credited so far - approved days - pending days,
applied separately to each leave type and calendar year.

Decisions (see README "Leave rules decisions"):
- Casual: 1 day credited on the 1st of each month, 12 a year, no carry-forward.
- Sick: 8 days credited on 1 January (or on the joining date for joiners).
- Joining month counts only if the person joins on or before the 15th.
- Joiners get sick leave pro-rated as 8 x months left / 12, rounded to the
  nearest whole day (the result is never exactly half a day).
- Weekends (Saturday, Sunday) and listed holidays are never charged.
"""

from datetime import date, timedelta

CASUAL, SICK = "CASUAL", "SICK"
CASUAL_PER_YEAR = 12
SICK_PER_YEAR = 8
JOINING_CUTOFF_DAY = 15


def first_credit_month(joined: date, year: int) -> int:
    """1-12 = first month that earns leave in `year`; 13 = none."""
    if joined.year < year:
        return 1
    if joined.year > year:
        return 13
    return joined.month if joined.day <= JOINING_CUTOFF_DAY else joined.month + 1


def credited(kind: str, joined: date, year: int, today: date) -> int:
    """Days of `kind` credited for `year`, as of `today`."""
    if today < date(year, 1, 1) or today < joined:
        return 0
    first = first_credit_month(joined, year)
    if kind == CASUAL:
        last = 12 if today.year > year else today.month
        return max(0, last - first + 1)
    if kind == SICK:
        months = 13 - first
        return (SICK_PER_YEAR * months + 6) // 12  # nearest whole day
    raise ValueError(f"unknown leave type {kind!r}")


def is_weekend(d: date) -> bool:
    return d.weekday() >= 5


def chargeable_days(start: date, end: date, holidays: set[date]) -> list[date]:
    """Working days between start and end inclusive: not a weekend, not a holiday."""
    n = (end - start).days + 1
    days = (start + timedelta(i) for i in range(n))
    return [d for d in days if not is_weekend(d) and d not in holidays]


def days_by_year(days: list[date]) -> dict[int, int]:
    out: dict[int, int] = {}
    for d in days:
        out[d.year] = out.get(d.year, 0) + 1
    return out
