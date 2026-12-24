from typing import Literal

from fastapi import APIRouter, Body, Query
from pydantic import ValidationError
from fastapi.exceptions import RequestValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app import audit, permissions
from app.deps import DB, CurrentUser
from app.employees import service
from app.employees.schemas import (
    ActionResult,
    AdminUpdate,
    EmployeeCreate,
    EmployeeDetail,
    EmployeeListItem,
    EmployeeRef,
    PasswordResetIn,
    SelfUpdate,
)
from app.errors import BadRequest, Forbidden
from app.models import Employee, Role
from app.security import end_all_sessions, hash_password

router = APIRouter(prefix="/api/employees", tags=["employees"])


def ref(e: Employee | None) -> EmployeeRef | None:
    return EmployeeRef(id=e.id, code=e.code, name=e.name) if e else None


def detail(db: Session, e: Employee, level: str) -> EmployeeDetail:
    out = EmployeeDetail(
        id=e.id, code=e.code, name=e.name, email=e.email, role=e.role, department=e.department,
        designation=e.designation, joined_on=e.joined_on, is_active=e.is_active,
        manager=ref(e.manager), access=level,
    )
    if level == "full":
        out.phone, out.address, out.emergency_contact = e.phone, e.address, e.emergency_contact
        out.created_at = e.created_at
        reports = db.scalars(select(Employee).where(Employee.manager_id == e.id, Employee.is_active)
                             .order_by(Employee.name)).all()
        out.direct_reports = [ref(r) for r in reports]
    return out


@router.get("", response_model=list[EmployeeListItem])
def list_employees(
    user: CurrentUser, db: DB,
    q: str | None = Query(default=None, max_length=100, description="Search name, email or code"),
    status: Literal["active", "inactive", "all"] = "active",
    department: str | None = Query(default=None, max_length=80),
    role: Role | None = None,
):
    stmt = permissions.visible_employees_stmt(user)
    if status == "active":
        stmt = stmt.where(Employee.is_active)
    elif status == "inactive":
        stmt = stmt.where(~Employee.is_active)
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Employee.name).like(like), Employee.email.like(like),
                              func.lower(Employee.code).like(like)))
    if department:
        stmt = stmt.where(Employee.department == department)
    if role:
        stmt = stmt.where(Employee.role == role)
    employees = db.scalars(stmt.order_by(Employee.name)).unique().all()

    report = aliased(Employee)
    counts = dict(db.execute(
        select(report.manager_id, func.count()).where(report.is_active, report.manager_id.is_not(None))
        .group_by(report.manager_id)).all())
    return [
        EmployeeListItem(
            id=e.id, code=e.code, name=e.name, email=e.email, role=e.role, department=e.department,
            designation=e.designation, joined_on=e.joined_on, is_active=e.is_active,
            manager=ref(e.manager), direct_report_count=counts.get(e.id, 0))
        for e in employees
    ]


@router.get("/options", response_model=dict)
def options(user: CurrentUser, db: DB):
    """Dropdown data for HR forms: possible managers and known departments."""
    permissions.require_hr(user)
    managers = db.scalars(select(Employee).where(
        Employee.is_active, Employee.role.in_(service.MANAGER_ROLES)).order_by(Employee.name)).all()
    departments = db.scalars(select(Employee.department).where(Employee.department != "").distinct()
                             .order_by(Employee.department)).all()
    return {
        "managers": [ref(m).model_dump() | {"role": m.role} for m in managers],
        "departments": departments,
        "next_code": service.next_code(db),
    }


@router.get("/{employee_id}", response_model=EmployeeDetail)
def get_employee(employee_id: int, user: CurrentUser, db: DB):
    employee, level = permissions.get_visible_employee(db, user, employee_id)
    return detail(db, employee, level)


@router.post("", response_model=EmployeeDetail, status_code=201)
def create_employee(body: EmployeeCreate, user: CurrentUser, db: DB):
    permissions.require_hr(user)
    email = service.normalize_email(body.email)
    code = (body.code or "").strip().upper() or service.next_code(db)
    service.check_unique(db, None, email=email, code=code)
    service.check_manager(db, None, body.manager_id)
    employee = Employee(
        code=code, name=body.name, email=email, role=body.role, department=body.department,
        designation=body.designation, manager_id=body.manager_id, joined_on=body.joined_on,
        is_active=True, password_hash=hash_password(body.password), phone=body.phone,
        address=body.address, emergency_contact=body.emergency_contact,
    )
    db.add(employee)
    db.flush()
    audit.record(db, user.id, "employee.create", "employee", employee.id, None, service.snapshot(employee))
    db.commit()
    db.refresh(employee)
    return detail(db, employee, "full")


@router.patch("/{employee_id}", response_model=EmployeeDetail)
def update_employee(employee_id: int, user: CurrentUser, db: DB, body: dict = Body(...)):
    """HR admins edit everything. Anyone else may edit only their own phone,
    address and emergency contact; other fields (e.g. role) get a 422."""
    employee, level = permissions.get_visible_employee(db, user, employee_id, need="full")
    if not permissions.is_hr(user) and employee.id != user.id:
        raise Forbidden()
    schema = AdminUpdate if permissions.is_hr(user) else SelfUpdate
    try:
        data = schema.model_validate(body)
    except ValidationError as e:
        raise RequestValidationError(
            [err | {"loc": ("body", *err["loc"])} for err in e.errors(include_url=False)]) from None
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequest("Nothing to update.")
    before = service.snapshot(employee)

    if isinstance(data, AdminUpdate):
        for required in ("name", "email", "role", "joined_on"):
            if required in changes and changes[required] is None:
                raise BadRequest(f"{required} cannot be empty.", field=required)
        if "email" in changes:
            changes["email"] = service.normalize_email(changes["email"])
            service.check_unique(db, employee.id, email=changes["email"])
        if "role" in changes:
            service.check_role_change(db, user, employee, changes["role"])
        if "manager_id" in changes:
            service.check_manager(db, employee.id, changes["manager_id"])
        if "joined_on" in changes:
            service.check_joining_date_change(db, employee, changes["joined_on"])

    text_fields = {"phone", "address", "emergency_contact", "department", "designation"}
    for key, value in changes.items():
        if value is None and key in text_fields:
            value = ""
        setattr(employee, key, value)
    after = service.snapshot(employee)
    if before != after:
        action = "employee.role_change" if before["role"] != after["role"] else "employee.update"
        audit.record(db, user.id, action, "employee", employee.id, before, after)
    db.commit()
    db.refresh(employee)
    return detail(db, employee, "full")


@router.post("/{employee_id}/deactivate", response_model=ActionResult)
def deactivate_employee(employee_id: int, user: CurrentUser, db: DB):
    permissions.require_hr(user)
    employee, _ = permissions.get_visible_employee(db, user, employee_id, need="full")
    warnings = service.deactivate(db, user, employee)
    db.commit()
    db.refresh(employee)
    return ActionResult(employee=detail(db, employee, "full"), warnings=warnings)


@router.post("/{employee_id}/reactivate", response_model=ActionResult)
def reactivate_employee(employee_id: int, user: CurrentUser, db: DB):
    permissions.require_hr(user)
    employee, _ = permissions.get_visible_employee(db, user, employee_id, need="full")
    warnings = service.reactivate(db, user, employee)
    db.commit()
    db.refresh(employee)
    return ActionResult(employee=detail(db, employee, "full"), warnings=warnings)


@router.post("/{employee_id}/password", status_code=204)
def reset_password(employee_id: int, body: PasswordResetIn, user: CurrentUser, db: DB):
    permissions.require_hr(user)
    employee, _ = permissions.get_visible_employee(db, user, employee_id, need="full")
    employee.password_hash = hash_password(body.new_password)
    end_all_sessions(db, employee.id)
    audit.record(db, user.id, "employee.password_reset", "employee", employee.id)
    db.commit()
