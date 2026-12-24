"""Leave balances and request lifecycle. Plain rules; no LLM anywhere here.

Balance for (person, type, year) = credited so far - approved days - pending days.
It is computed on every read from the joining date and the leave_days rows, so
it can never drift, and rejecting or cancelling a request returns its days
simply because its rows stop matching the PENDING/APPROVED filter.
"""

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import extract, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, permissions
from app.errors import BadRequest, Conflict, Forbidden
from app.holidays import holiday_map, years_with_holidays
from app.leave import rules
from app.models import (
    ACTIVE_LEAVE_STATUSES,
    Employee,
    LeaveDay,
    LeaveRequest,
    LeaveStatus,
    LeaveType,
)

MAX_SPAN_DAYS = 92
TYPE_LABEL = {LeaveType.CASUAL: "casual", LeaveType.SICK: "sick"}


def fmt(d: date) -> str:
    return d.strftime("%a %d %b %Y")


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


@dataclass
class Balance:
    type: str
    year: int
    credited: int
    used: int
    pending: int
    available: int


def balance(db: Session, employee: Employee, kind: str, year: int, today: date,
            exclude_request_id: int | None = None) -> Balance:
    credited = rules.credited(kind, employee.joined_on, year, today)
    stmt = (
        select(LeaveRequest.status, func.count(LeaveDay.id))
        .join(LeaveDay, LeaveDay.request_id == LeaveRequest.id)
        .where(
            LeaveRequest.employee_id == employee.id,
            LeaveRequest.type == kind,
            LeaveRequest.status.in_(ACTIVE_LEAVE_STATUSES),
            extract("year", LeaveDay.date) == year,
        )
        .group_by(LeaveRequest.status)
    )
    if exclude_request_id is not None:
        stmt = stmt.where(LeaveRequest.id != exclude_request_id)
    counts = dict(db.execute(stmt).all())
    used = counts.get(LeaveStatus.APPROVED, 0)
    pending = counts.get(LeaveStatus.PENDING, 0)
    return Balance(kind, year, credited, used, pending, credited - used - pending)


def balances(db: Session, employee: Employee, year: int, today: date) -> list[Balance]:
    return [balance(db, employee, k, year, today) for k in (LeaveType.CASUAL, LeaveType.SICK)]


@dataclass
class Preview:
    type: str
    start_date: date
    end_date: date
    calendar_days: int = 0
    charged_dates: list[date] = field(default_factory=list)
    excluded: list[dict] = field(default_factory=list)
    by_year: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    summary: str = ""
    ok: bool = False
    error: str | None = None
    error_kind: str | None = None  # "invalid" | "overlap" | "balance"

    def as_dict(self) -> dict:
        return asdict(self)


def _overlapping(db: Session, employee_id: int, start: date, end: date) -> LeaveRequest | None:
    return db.scalar(
        select(LeaveRequest).where(
            LeaveRequest.employee_id == employee_id,
            LeaveRequest.status.in_(ACTIVE_LEAVE_STATUSES),
            LeaveRequest.start_date <= end,
            LeaveRequest.end_date >= start,
        ).order_by(LeaveRequest.start_date).limit(1)
    )


def describe(req: LeaveRequest) -> str:
    span = fmt(req.start_date) if req.start_date == req.end_date else f"{fmt(req.start_date)} to {fmt(req.end_date)}"
    return f"your {req.status.lower()} {TYPE_LABEL.get(req.type, req.type.lower())} leave request #{req.id} ({span})"


def preview(db: Session, employee: Employee, kind: str, start: date, end: date, today: date) -> Preview:
    """Everything the apply step checks, without saving. The form shows this live."""
    p = Preview(type=kind, start_date=start, end_date=end)
    label = TYPE_LABEL.get(kind, kind.lower())

    if end < start:
        p.error, p.error_kind = "The end date is before the start date.", "invalid"
        return p
    p.calendar_days = (end - start).days + 1
    if p.calendar_days > MAX_SPAN_DAYS:
        p.error, p.error_kind = f"A single request can cover at most {MAX_SPAN_DAYS} calendar days.", "invalid"
        return p
    if start < employee.joined_on:
        p.error = f"The leave starts before your joining date ({fmt(employee.joined_on)})."
        p.error_kind = "invalid"
        return p
    if not employee.is_active:
        p.error, p.error_kind = "This account is deactivated.", "invalid"
        return p

    hols = holiday_map(db, start, end)
    p.charged_dates = rules.chargeable_days(start, end, set(hols))
    d = start
    while d <= end:
        if rules.is_weekend(d):
            reason = "weekend" if d not in hols else f"weekend ({hols[d]})"
            p.excluded.append({"date": d, "reason": reason})
        elif d in hols:
            p.excluded.append({"date": d, "reason": f"holiday: {hols[d]}"})
        d += timedelta(days=1)

    loaded = years_with_holidays(db)
    for year in sorted({start.year, end.year}):
        if year not in loaded:
            p.warnings.append(
                f"No holiday list is loaded for {year}, so only weekends were excluded for dates in {year}.")

    holiday_notes = [f"{x['date'].strftime('%d %b')} is a holiday ({x['reason'].removeprefix('holiday: ')})"
                     for x in p.excluded if x["reason"].startswith("holiday")]
    p.summary = (f"{plural(p.calendar_days, 'calendar day')}, {len(p.charged_dates)} charged"
                 + (f"; {'; '.join(holiday_notes)}" if holiday_notes else ""))

    if not p.charged_dates:
        p.error = ("Every date in this range is a weekend or a holiday, so there is nothing to charge. "
                   "Choose at least one working day.")
        p.error_kind = "invalid"
        return p

    clash = _overlapping(db, employee.id, start, end)
    if clash is not None:
        p.error = f"These dates overlap {describe(clash)}. Cancel it first or choose other dates."
        p.error_kind = "overlap"
        return p

    for year, need in sorted(rules.days_by_year(p.charged_dates).items()):
        b = balance(db, employee, kind, year, today)
        p.by_year.append({"year": year, "needed": need, **asdict(b)})
        if need > b.available:
            if b.credited == 0 and year > today.year:
                p.error = (f"No {label} leave for {year} has been credited yet: {label} leave for {year} "
                           f"starts being credited on 1 Jan {year}.")
            else:
                held = f" ({plural(b.pending, 'day')} held by pending requests)" if b.pending else ""
                p.error = (f"You asked for {plural(need, f'{label} day')} in {year} but have "
                           f"{max(b.available, 0)} available{held}.")
                if kind == LeaveType.CASUAL and year == today.year and b.credited < 12:
                    p.error += f" Casual leave is credited 1 day per month; {b.credited} credited so far this year."
            p.error_kind = "balance"
            return p

    p.ok = True
    return p


def apply(db: Session, employee: Employee, kind: str, start: date, end: date, reason: str,
          today: date) -> tuple[LeaveRequest, list[str]]:
    """One transaction. The employee row lock makes two quick submissions run
    one after the other, so they cannot both spend the last day."""
    db.execute(select(Employee.id).where(Employee.id == employee.id).with_for_update())
    db.refresh(employee)
    p = preview(db, employee, kind, start, end, today)
    if not p.ok:
        db.rollback()
        raise (Conflict if p.error_kind == "overlap" else BadRequest)(p.error or "Invalid request.")
    req = LeaveRequest(employee_id=employee.id, type=kind, start_date=start, end_date=end,
                       days=len(p.charged_dates), status=LeaveStatus.PENDING, reason=reason)
    req.leave_days = [LeaveDay(date=d) for d in p.charged_dates]
    db.add(req)
    try:
        db.flush()
    except IntegrityError as e:  # the database overlap guard, as a last line of defence
        db.rollback()
        if "no_overlapping_leave" in str(e.orig):
            raise Conflict("These dates overlap another pending or approved request.") from None
        raise
    db.commit()
    db.refresh(req)
    return req, p.warnings


def _lock_request(db: Session, user: Employee, request_id: int) -> LeaveRequest:
    req = db.scalar(select(LeaveRequest).where(LeaveRequest.id == request_id).with_for_update(of=LeaveRequest))
    if req is None or not permissions.can_view_leave(user, req):
        raise Forbidden()
    return req


def snapshot(req: LeaveRequest) -> dict:
    return {"status": req.status, "type": req.type, "start_date": req.start_date.isoformat(),
            "end_date": req.end_date.isoformat(), "days": req.days, "employee_id": req.employee_id}


def decide(db: Session, user: Employee, request_id: int, approve: bool, note: str) -> LeaveRequest:
    req = _lock_request(db, user, request_id)
    verb = "approved" if approve else "rejected"
    if req.status != LeaveStatus.PENDING:
        raise Conflict(f"This request is already {req.status.lower()}, so it cannot be {verb}.")
    if req.employee_id == user.id:
        raise Forbidden("You cannot approve or reject your own leave request.")
    if not permissions.can_decide_leave(user, req):
        raise Forbidden("Only the employee's direct manager or an HR admin can decide this request.")
    before = snapshot(req)
    req.status = LeaveStatus.APPROVED if approve else LeaveStatus.REJECTED
    req.decided_by = user.id
    req.decided_at = datetime.now(timezone.utc)
    req.decision_note = note
    audit.record(db, user.id, f"leave.{'approve' if approve else 'reject'}", "leave_request", req.id,
                 before, snapshot(req))
    db.commit()
    db.refresh(req)
    return req


def cancel(db: Session, user: Employee, request_id: int, note: str, today: date) -> LeaveRequest:
    req = _lock_request(db, user, request_id)
    if req.status in (LeaveStatus.REJECTED, LeaveStatus.CANCELLED):
        raise Conflict(f"This request is already {req.status.lower()}, so it cannot be cancelled.")
    if not permissions.can_cancel_leave(user, req, today):
        if req.status == LeaveStatus.APPROVED and req.employee_id == user.id:
            raise Conflict(f"This leave started on {fmt(req.start_date)}. Approved leave can only be "
                           "cancelled before it starts; ask HR to cancel it.")
        raise Forbidden("Only the applicant or an HR admin can cancel this request.")
    before = snapshot(req)
    req.status = LeaveStatus.CANCELLED
    req.cancelled_by = user.id
    req.cancelled_at = datetime.now(timezone.utc)
    if note:
        req.decision_note = note
    audit.record(db, user.id, "leave.cancel", "leave_request", req.id, before, snapshot(req))
    db.commit()
    db.refresh(req)
    return req
