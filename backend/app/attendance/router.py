"""Attendance: present / absent / half-day per working day.

Weekends, holidays and approved leave are shown in the monthly view but never
stored as attendance. Half-day attendance does not use any leave balance.
"""

import calendar
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import permissions
from app.deps import DB, CurrentUser, Today
from app.errors import BadRequest, Conflict, Forbidden
from app.holidays import holiday_map
from app.leave.rules import is_weekend
from app.leave.service import fmt
from app.models import Attendance, AttendanceStatus, Employee, LeaveDay, LeaveRequest, LeaveStatus

router = APIRouter(prefix="/api/attendance", tags=["attendance"])
Day = date  # alias: a field below is itself called "date"


class MarkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_id: int | None = None
    date: Day | None = None
    status: AttendanceStatus
    note: str = Field(default="", max_length=200)


def leave_on(db: Session, employee_ids: list[int], start: date, end: date, statuses) -> dict:
    """(employee_id, date) -> leave type, for charged leave days in the range."""
    rows = db.execute(
        select(LeaveRequest.employee_id, LeaveDay.date, LeaveRequest.type, LeaveRequest.status)
        .join(LeaveDay, LeaveDay.request_id == LeaveRequest.id)
        .where(LeaveRequest.employee_id.in_(employee_ids), LeaveRequest.status.in_(statuses),
               LeaveDay.date.between(start, end))
    ).all()
    return {(r.employee_id, r.date): (r.type, r.status) for r in rows}


def _mark_target(db: Session, user: Employee, body: MarkIn, today: date) -> tuple[Employee, date]:
    day = body.date or today
    employee_id = body.employee_id or user.id
    employee, _ = permissions.get_visible_employee(db, user, employee_id)
    if not permissions.can_mark_attendance(user, employee, day, today):
        if employee.id == user.id:
            raise Forbidden(f"You can only mark your own attendance for today ({fmt(today)}).")
        raise Forbidden("Only HR admins can mark attendance for other people.")
    return employee, day


def _check_day(db: Session, employee: Employee, day: date, today: date) -> None:
    if day > today:
        raise BadRequest("Attendance cannot be marked for a future date.", field="date")
    if day < employee.joined_on:
        raise BadRequest(f"{employee.name} joined on {fmt(employee.joined_on)}; "
                         "attendance before that date is not allowed.", field="date")
    if not employee.is_active:
        raise BadRequest(f"{employee.name} is deactivated; their attendance history is read-only.")
    if is_weekend(day):
        raise BadRequest(f"{fmt(day)} is a weekend. Attendance is only marked on working days.", field="date")
    hol = holiday_map(db, day, day)
    if hol:
        raise BadRequest(f"{fmt(day)} is a holiday ({hol[day]}). Attendance is only marked on working days.",
                         field="date")
    leave = leave_on(db, [employee.id], day, day, [LeaveStatus.APPROVED])
    if leave:
        kind = leave[(employee.id, day)][0].lower()
        raise Conflict(f"{employee.name} has approved {kind} leave on {fmt(day)}. Cancel the leave first "
                       "if they worked that day.")


@router.post("")
def mark(body: MarkIn, user: CurrentUser, db: DB, today: Today):
    employee, day = _mark_target(db, user, body, today)
    _check_day(db, employee, day, today)
    row = db.scalar(select(Attendance).where(Attendance.employee_id == employee.id, Attendance.date == day))
    if row is None:
        row = Attendance(employee_id=employee.id, date=day)
        db.add(row)
    row.status = body.status
    row.note = body.note.strip()
    row.marked_by = user.id
    row.marked_at = datetime.now(timezone.utc)
    db.commit()
    return {"employee_id": employee.id, "date": day, "status": row.status, "note": row.note}


@router.delete("", status_code=204)
def clear(user: CurrentUser, db: DB, employee_id: int, date: date):
    permissions.require_hr(user)
    row = db.scalar(select(Attendance).where(Attendance.employee_id == employee_id, Attendance.date == date))
    if row is None:
        raise Forbidden()
    db.delete(row)
    db.commit()


def _day_kind(day: date, today: date, joined: date, hols: dict, leave: tuple | None, att: Attendance | None):
    if day < joined:
        return "BEFORE_JOINING", None
    if is_weekend(day):
        return "WEEKEND", None
    if day in hols:
        return "HOLIDAY", hols[day]
    if leave and leave[1] == LeaveStatus.APPROVED:
        return "LEAVE", f"{leave[0].title()} leave"
    if att is not None:
        return att.status, att.note or None
    if day > today:
        return "FUTURE", None
    return "NOT_MARKED", None


@router.get("/month")
def month_view(user: CurrentUser, db: DB, today: Today,
               month: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM"),
               employee_id: int | None = None):
    employee = user if employee_id in (None, user.id) else permissions.get_visible_employee(db, user, employee_id)[0]
    year, mon = map(int, month.split("-"))
    start = date(year, mon, 1)
    end = date(year, mon, calendar.monthrange(year, mon)[1])
    hols = holiday_map(db, start, end)
    leave = leave_on(db, [employee.id], start, end, [LeaveStatus.APPROVED, LeaveStatus.PENDING])
    atts = {a.date: a for a in db.scalars(select(Attendance).where(
        Attendance.employee_id == employee.id, Attendance.date.between(start, end))).all()}

    days, summary = [], {"PRESENT": 0, "HALF_DAY": 0, "ABSENT": 0, "LEAVE": 0, "NOT_MARKED": 0,
                         "HOLIDAY": 0, "WEEKEND": 0, "working_days": 0}
    d = start
    while d <= end:
        lv = leave.get((employee.id, d))
        kind, label = _day_kind(d, today, employee.joined_on, hols, lv, atts.get(d))
        if kind in summary:
            summary[kind] += 1
        if kind not in ("WEEKEND", "HOLIDAY", "BEFORE_JOINING"):
            summary["working_days"] += 1
        days.append({
            "date": d, "weekday": d.strftime("%a"), "kind": kind, "label": label,
            "pending_leave": bool(lv and lv[1] == LeaveStatus.PENDING),
            "can_mark": (kind in ("NOT_MARKED", "PRESENT", "ABSENT", "HALF_DAY") and d <= today
                         and employee.is_active and permissions.can_mark_attendance(user, employee, d, today)),
        })
        d += timedelta(days=1)
    return {
        "employee": {"id": employee.id, "code": employee.code, "name": employee.name,
                     "joined_on": employee.joined_on, "is_active": employee.is_active},
        "month": month, "today": today, "days": days, "summary": summary,
        "prev_month": (start - timedelta(days=1)).strftime("%Y-%m"),
        "next_month": (end + timedelta(days=1)).strftime("%Y-%m"),
    }


@router.get("/day")
def day_roster(user: CurrentUser, db: DB, today: Today, day: date | None = Query(default=None, alias="date")):
    """Everyone the user can see, with their status on one day. HR uses it to mark anyone."""
    day = day or today
    people = db.scalars(permissions.visible_employees_stmt(user)
                        .where(Employee.is_active, Employee.joined_on <= day)
                        .order_by(Employee.name)).unique().all()
    ids = [p.id for p in people]
    hols = holiday_map(db, day, day)
    leave = leave_on(db, ids, day, day, [LeaveStatus.APPROVED, LeaveStatus.PENDING]) if ids else {}
    atts = {a.employee_id: a for a in db.scalars(select(Attendance).where(
        Attendance.employee_id.in_(ids), Attendance.date == day)).all()} if ids else {}
    rows = []
    for p in people:
        lv = leave.get((p.id, day))
        kind, label = _day_kind(day, today, p.joined_on, hols, lv, atts.get(p.id))
        rows.append({
            "employee": {"id": p.id, "code": p.code, "name": p.name, "department": p.department},
            "kind": kind, "label": label, "pending_leave": bool(lv and lv[1] == LeaveStatus.PENDING),
            "can_mark": kind in ("NOT_MARKED", "PRESENT", "ABSENT", "HALF_DAY") and day <= today
                        and permissions.can_mark_attendance(user, p, day, today),
        })
    return {
        "date": day, "today": today, "weekday": day.strftime("%A"),
        "is_weekend": is_weekend(day), "holiday": hols.get(day), "rows": rows,
    }
