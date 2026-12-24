"""Dashboard: headcount, today's attendance, pending approvals - scoped by role.
HR sees the whole company, a manager their direct reports, an employee themselves."""

from collections import Counter
from dataclasses import asdict

from fastapi import APIRouter
from sqlalchemy import func, select

from app import permissions
from app.attendance.router import leave_on
from app.deps import DB, CurrentUser, Today
from app.holidays import holiday_map
from app.leave import service as leave_service
from app.leave.rules import is_weekend
from app.models import Attendance, Employee, LeaveRequest, LeaveStatus, Role

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(user: CurrentUser, db: DB, today: Today):
    if permissions.is_hr(user):
        scope, people_stmt = "company", select(Employee)
    elif permissions.is_manager(user):
        scope, people_stmt = "team", select(Employee).where(Employee.manager_id == user.id)
    else:
        scope, people_stmt = "self", select(Employee).where(Employee.id == user.id)

    people = db.scalars(people_stmt).unique().all()
    active = [p for p in people if p.is_active]
    present_today = [p for p in active if p.joined_on <= today]
    ids = [p.id for p in present_today]

    hol = holiday_map(db, today, today).get(today)
    non_working = is_weekend(today) or hol is not None
    att = Counter()
    if ids and not non_working:
        for status, n in db.execute(select(Attendance.status, func.count()).where(
                Attendance.employee_id.in_(ids), Attendance.date == today).group_by(Attendance.status)).all():
            att[status] = n
    on_leave = 0
    if ids and not non_working:
        on_leave = sum(1 for (_, _), (_, st) in leave_on(db, ids, today, today, [LeaveStatus.APPROVED]).items()
                       if st == LeaveStatus.APPROVED)
    expected = 0 if non_working else len(ids)
    marked = att["PRESENT"] + att["HALF_DAY"] + att["ABSENT"]
    attendance = {
        "expected": expected, "present": att["PRESENT"], "half_day": att["HALF_DAY"],
        "absent": att["ABSENT"], "on_leave": on_leave,
        "not_marked": max(expected - marked - on_leave, 0),
        "non_working_reason": ("Weekend" if is_weekend(today) else f"Holiday: {hol}") if non_working else None,
    }

    if scope == "company":
        pending_stmt = select(LeaveRequest).where(LeaveRequest.status == LeaveStatus.PENDING,
                                                  LeaveRequest.employee_id != user.id)
    elif scope == "team":
        pending_stmt = (select(LeaveRequest).join(Employee, Employee.id == LeaveRequest.employee_id)
                        .where(LeaveRequest.status == LeaveStatus.PENDING, Employee.manager_id == user.id))
    else:
        pending_stmt = select(LeaveRequest).where(LeaveRequest.status == LeaveStatus.PENDING,
                                                  LeaveRequest.employee_id == user.id)
    pending = db.scalars(pending_stmt.order_by(LeaveRequest.start_date)).unique().all()

    by_dept = Counter(p.department or "Unassigned" for p in active)
    by_role = Counter(p.role for p in active)
    recent_joiners = sorted((p for p in active if p.joined_on.year == today.year), key=lambda p: p.joined_on,
                            reverse=True)[:5]
    return {
        "scope": scope,
        "today": today,
        "headcount": {
            "active": len(active), "inactive": len(people) - len(active),
            "by_department": dict(sorted(by_dept.items())),
            "by_role": {r: by_role.get(r, 0) for r in (Role.HR_ADMIN, Role.MANAGER, Role.EMPLOYEE)},
        },
        "attendance_today": attendance,
        "pending_approvals": {
            "count": len(pending),
            "items": [{"id": r.id, "employee": {"id": r.employee.id, "name": r.employee.name},
                       "type": r.type, "start_date": r.start_date, "end_date": r.end_date, "days": r.days}
                      for r in pending[:8]],
        },
        "my_balance": [asdict(b) for b in leave_service.balances(db, user, today.year, today)],
        "recent_joiners": [{"id": p.id, "name": p.name, "joined_on": p.joined_on, "department": p.department}
                           for p in recent_joiners] if scope != "self" else [],
    }
