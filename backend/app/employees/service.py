"""Employee rules shared by the API and the Excel import."""

import re
from datetime import date, datetime, timezone

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import audit
from app.errors import BadRequest, Conflict
from app.models import (
    Attendance,
    Employee,
    LeaveDay,
    LeaveRequest,
    LeaveStatus,
    Role,
)
from app.security import end_all_sessions

MANAGER_ROLES = (Role.MANAGER, Role.HR_ADMIN)


def normalize_email(raw: str, field: str = "email") -> str:
    raw = (raw or "").strip()
    try:
        return validate_email(raw, check_deliverability=False).normalized.lower()
    except EmailNotValidError as e:
        raise BadRequest(f"'{raw}' is not a valid email address ({e}).", field=field) from None


def next_code(db: Session) -> str:
    codes = db.scalars(select(Employee.code)).all()
    nums = [int(m.group(1)) for c in codes if (m := re.fullmatch(r"NW(\d+)", c))]
    return f"NW{(max(nums) + 1 if nums else 1):03d}"


def snapshot(e: Employee) -> dict:
    return {
        "code": e.code, "name": e.name, "email": e.email, "role": e.role,
        "department": e.department, "designation": e.designation, "manager_id": e.manager_id,
        "joined_on": e.joined_on.isoformat(), "is_active": e.is_active,
    }


def check_manager(db: Session, employee_id: int | None, manager_id: int | None) -> Employee | None:
    """A manager must exist, be active, hold a manager role, and not create a loop."""
    if manager_id is None:
        return None
    if employee_id is not None and manager_id == employee_id:
        raise BadRequest("A person cannot be their own manager.", field="manager_id")
    manager = db.get(Employee, manager_id)
    if manager is None:
        raise BadRequest("The chosen manager does not exist.", field="manager_id")
    if not manager.is_active:
        raise BadRequest(f"{manager.name} is deactivated and cannot be a manager.", field="manager_id")
    if manager.role not in MANAGER_ROLES:
        raise BadRequest(
            f"{manager.name} has the role Employee. Make them a Manager first, then assign reports.",
            field="manager_id")
    if employee_id is not None:
        seen = set()
        cursor = manager
        while cursor is not None and cursor.id not in seen:
            if cursor.manager_id == employee_id:
                raise BadRequest(
                    f"That would create a reporting loop: {manager.name} already reports (directly or "
                    "indirectly) to this person.", field="manager_id")
            seen.add(cursor.id)
            cursor = db.get(Employee, cursor.manager_id) if cursor.manager_id else None
    return manager


def active_reports_count(db: Session, employee_id: int) -> int:
    return db.scalar(select(func.count()).select_from(Employee).where(
        Employee.manager_id == employee_id, Employee.is_active)) or 0


def active_hr_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Employee).where(
        Employee.role == Role.HR_ADMIN, Employee.is_active)) or 0


def check_unique(db: Session, employee_id: int | None, email: str | None = None, code: str | None = None):
    if email is not None:
        other = db.scalar(select(Employee.id).where(Employee.email == email))
        if other is not None and other != employee_id:
            raise Conflict(f"Another person already uses the email {email}.", field="email")
    if code is not None:
        other = db.scalar(select(Employee.id).where(func.lower(Employee.code) == code.lower()))
        if other is not None and other != employee_id:
            raise Conflict(f"Employee code {code} is already taken.", field="code")


def check_joining_date_change(db: Session, employee: Employee, new_joined: date) -> None:
    """Moving the joining date later must not strand existing leave or attendance before it."""
    if new_joined <= employee.joined_on:
        return
    leave_before = db.scalar(
        select(func.count()).select_from(LeaveDay).join(LeaveRequest).where(
            LeaveRequest.employee_id == employee.id,
            LeaveRequest.status.in_([LeaveStatus.PENDING, LeaveStatus.APPROVED]),
            LeaveDay.date < new_joined))
    att_before = db.scalar(select(func.count()).select_from(Attendance).where(
        Attendance.employee_id == employee.id, Attendance.date < new_joined))
    if leave_before or att_before:
        raise BadRequest(
            f"{employee.name} has leave or attendance before {new_joined.isoformat()}. "
            "Cancel or correct those first, then change the joining date.", field="joined_on")


def check_role_change(db: Session, actor: Employee, employee: Employee, new_role: str) -> None:
    if new_role == employee.role:
        return
    if employee.role == Role.HR_ADMIN and employee.is_active and active_hr_count(db) <= 1:
        raise BadRequest("This is the last active HR admin. Make someone else an HR admin first.", field="role")
    if employee.id == actor.id:
        raise BadRequest("You cannot change your own role. Ask another HR admin.", field="role")
    if new_role == Role.EMPLOYEE and active_reports_count(db, employee.id):
        raise BadRequest(
            f"{employee.name} still has {active_reports_count(db, employee.id)} direct report(s). "
            "Reassign them before changing the role to Employee.", field="role")


def cancel_pending_leave(db: Session, employee_id: int, actor_id: int | None, note: str) -> int:
    result = db.execute(
        update(LeaveRequest)
        .where(LeaveRequest.employee_id == employee_id, LeaveRequest.status == LeaveStatus.PENDING)
        .values(status=LeaveStatus.CANCELLED, cancelled_by=actor_id,
                cancelled_at=datetime.now(timezone.utc), decision_note=note)
    )
    return result.rowcount or 0


def deactivate(db: Session, actor: Employee, employee: Employee) -> list[str]:
    if employee.id == actor.id:
        raise BadRequest("You cannot deactivate your own account.")
    if not employee.is_active:
        raise Conflict(f"{employee.name} is already deactivated.")
    if employee.role == Role.HR_ADMIN and active_hr_count(db) <= 1:
        raise BadRequest("This is the last active HR admin and cannot be deactivated.")
    warnings = []
    reports = active_reports_count(db, employee.id)
    if reports:
        warnings.append(
            f"{employee.name} still has {reports} active direct report(s). Their leave can now only be "
            "decided by HR until you assign a new manager.")
    before = snapshot(employee)
    cancelled = cancel_pending_leave(db, employee.id, actor.id, "Cancelled automatically: employee deactivated.")
    if cancelled:
        warnings.append(f"{cancelled} pending leave request(s) were cancelled automatically.")
    employee.is_active = False
    end_all_sessions(db, employee.id)
    audit.record(db, actor.id, "employee.deactivate", "employee", employee.id, before, snapshot(employee))
    return warnings


def reactivate(db: Session, actor: Employee, employee: Employee) -> list[str]:
    if employee.is_active:
        raise Conflict(f"{employee.name} is already active.")
    warnings = []
    if employee.manager and not employee.manager.is_active:
        warnings.append(f"Their manager {employee.manager.name} is deactivated. Assign a new manager.")
    before = snapshot(employee)
    employee.is_active = True
    audit.record(db, actor.id, "employee.reactivate", "employee", employee.id, before, snapshot(employee))
    return warnings
