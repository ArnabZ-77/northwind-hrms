"""Every access decision in the app lives here, and every endpoint calls it.

The React app hides buttons for convenience only; removing those checks from
the screen changes nothing about what the API will return.

Rules (from the brief and the plan):
- HR admin: everything.
- Manager: own record in full; basic details of *direct* reports; decides
  leave for direct reports only; never their own.
- Employee: own record only.
- A forbidden ID and a non-existent ID return the same 403, so IDs cannot be probed.
"""

from datetime import date
from typing import Literal

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.errors import Forbidden
from app.models import Employee, LeaveRequest, LeaveStatus, Role

Level = Literal["full", "basic"]


def is_hr(user: Employee) -> bool:
    return user.role == Role.HR_ADMIN


def is_manager(user: Employee) -> bool:
    return user.role == Role.MANAGER


def require_hr(user: Employee) -> None:
    if not is_hr(user):
        raise Forbidden("Only HR admins can do this.")


def visible_employees_stmt(user: Employee) -> Select:
    """The only way lists of people are built: a query already scoped to the user."""
    stmt = select(Employee)
    if is_hr(user):
        return stmt
    if is_manager(user):
        return stmt.where(or_(Employee.id == user.id, Employee.manager_id == user.id))
    return stmt.where(Employee.id == user.id)


def visible_employee_ids_stmt(user: Employee) -> Select:
    return visible_employees_stmt(user).with_only_columns(Employee.id)


def access_level(user: Employee, employee: Employee) -> Level | None:
    if is_hr(user) or employee.id == user.id:
        return "full"
    if is_manager(user) and employee.manager_id == user.id:
        return "basic"
    return None


def get_visible_employee(db: Session, user: Employee, employee_id: int, need: Level = "basic") -> tuple[Employee, Level]:
    employee = db.get(Employee, employee_id)
    level = access_level(user, employee) if employee is not None else None
    if level is None or (need == "full" and level != "full"):
        raise Forbidden()
    return employee, level


def is_direct_manager_of(user: Employee, employee: Employee) -> bool:
    return user.role in (Role.MANAGER, Role.HR_ADMIN) and employee.manager_id == user.id


# Leave ---------------------------------------------------------------------

def can_view_leave(user: Employee, req: LeaveRequest) -> bool:
    return (
        is_hr(user)
        or req.employee_id == user.id
        or (is_manager(user) and req.employee.manager_id == user.id)
    )


def can_decide_leave(user: Employee, req: LeaveRequest) -> bool:
    """Direct manager or HR admin, never the applicant."""
    if req.employee_id == user.id:
        return False
    return is_hr(user) or (is_manager(user) and req.employee.manager_id == user.id)


def can_cancel_leave(user: Employee, req: LeaveRequest, today: date) -> bool:
    """Pending: applicant or HR. Approved: applicant before it starts; HR any time."""
    if req.status == LeaveStatus.PENDING:
        return req.employee_id == user.id or is_hr(user)
    if req.status == LeaveStatus.APPROVED:
        if is_hr(user):
            return True
        return req.employee_id == user.id and req.start_date > today
    return False


def leave_scope_stmt(user: Employee, scope: str) -> Select:
    """Leave requests the user may list. scope: mine | team | all."""
    stmt = select(LeaveRequest).join(Employee, Employee.id == LeaveRequest.employee_id)
    if scope == "mine":
        return stmt.where(LeaveRequest.employee_id == user.id)
    if scope == "team":
        if is_hr(user):
            return stmt.where(LeaveRequest.employee_id != user.id)
        if is_manager(user):
            return stmt.where(Employee.manager_id == user.id)
        raise Forbidden("Only managers and HR admins can see team leave.")
    if scope == "all":
        require_hr(user)
        return stmt
    raise Forbidden("Unknown scope.")


# Attendance ----------------------------------------------------------------

def can_view_attendance(user: Employee, employee: Employee) -> bool:
    return access_level(user, employee) is not None


def can_mark_attendance(user: Employee, employee: Employee, day: date, today: date) -> bool:
    """HR marks or corrects anyone; everyone else marks only themselves, only today."""
    if is_hr(user):
        return True
    return employee.id == user.id and day == today
