from dataclasses import asdict
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import extract, or_, select
from sqlalchemy.orm import Session

from app import permissions
from app.deps import DB, CurrentUser, Today
from app.employees.schemas import EmployeeRef
from app.errors import Forbidden
from app.leave import service
from app.models import Employee, LeaveRequest, LeaveStatus, LeaveType

router = APIRouter(prefix="/api/leave", tags=["leave"])

BALANCE_NOTE = (
    "Casual leave: 1 day is credited on the 1st of each month (12 a year) and unused days do not carry "
    "into the next year. Sick leave: 8 days are credited on 1 January. People who join mid-year get a "
    "pro-rated amount; the joining month counts if they join on or before the 15th. Pending requests "
    "hold days until they are approved, rejected or cancelled."
)


class LeaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: LeaveType
    start_date: date
    end_date: date
    reason: str = Field(default="", max_length=500)

    @field_validator("reason", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: LeaveType
    start_date: date
    end_date: date


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(default="", max_length=500)


class LeaveOut(BaseModel):
    id: int
    employee: EmployeeRef
    type: str
    start_date: date
    end_date: date
    days: int
    status: str
    reason: str
    created_at: datetime
    decided_by: EmployeeRef | None
    decided_at: datetime | None
    decision_note: str
    cancelled_by: EmployeeRef | None
    cancelled_at: datetime | None
    charged_dates: list[date]
    can_decide: bool
    can_cancel: bool


def _refs(db: Session, ids: set[int]) -> dict[int, EmployeeRef]:
    ids.discard(None)
    if not ids:
        return {}
    rows = db.execute(select(Employee.id, Employee.code, Employee.name).where(Employee.id.in_(ids))).all()
    return {r.id: EmployeeRef(id=r.id, code=r.code, name=r.name) for r in rows}


def to_out(db: Session, user: Employee, reqs: list[LeaveRequest], today: date) -> list[LeaveOut]:
    refs = _refs(db, {r.decided_by for r in reqs} | {r.cancelled_by for r in reqs})
    return [
        LeaveOut(
            id=r.id, employee=EmployeeRef(id=r.employee.id, code=r.employee.code, name=r.employee.name),
            type=r.type, start_date=r.start_date, end_date=r.end_date, days=r.days, status=r.status,
            reason=r.reason, created_at=r.created_at, decided_by=refs.get(r.decided_by),
            decided_at=r.decided_at, decision_note=r.decision_note, cancelled_by=refs.get(r.cancelled_by),
            cancelled_at=r.cancelled_at, charged_dates=sorted(d.date for d in r.leave_days),
            can_decide=r.status == LeaveStatus.PENDING and permissions.can_decide_leave(user, r),
            can_cancel=permissions.can_cancel_leave(user, r, today),
        )
        for r in reqs
    ]


@router.get("/balance")
def get_balance(user: CurrentUser, db: DB, today: Today,
                employee_id: int | None = None, year: int | None = Query(default=None, ge=2000, le=2100)):
    """Own balance by default. HR may look at anyone; a manager at a direct report."""
    employee = user if employee_id in (None, user.id) else permissions.get_visible_employee(db, user, employee_id)[0]
    year = year or today.year
    return {
        "employee": EmployeeRef(id=employee.id, code=employee.code, name=employee.name),
        "joined_on": employee.joined_on,
        "year": year,
        "today": today,
        "balances": [asdict(b) for b in service.balances(db, employee, year, today)],
        "note": BALANCE_NOTE,
    }


@router.post("/preview")
def preview_leave(body: PreviewIn, user: CurrentUser, db: DB, today: Today):
    return service.preview(db, user, body.type, body.start_date, body.end_date, today).as_dict()


@router.post("/requests", response_model=dict, status_code=201)
def apply_leave(body: LeaveIn, user: CurrentUser, db: DB, today: Today):
    """People apply only for themselves; the applicant is always the logged-in user."""
    req, warnings = service.apply(db, user, body.type, body.start_date, body.end_date, body.reason, today)
    return {"request": to_out(db, user, [req], today)[0].model_dump(mode="json"), "warnings": warnings}


@router.get("/requests", response_model=list[LeaveOut])
def list_requests(
    user: CurrentUser, db: DB, today: Today,
    scope: Literal["mine", "team", "all"] = "mine",
    status: LeaveStatus | None = None,
    year: int | None = Query(default=None, ge=2000, le=2100),
    employee_id: int | None = None,
):
    stmt = permissions.leave_scope_stmt(user, scope)
    if status:
        stmt = stmt.where(LeaveRequest.status == status)
    if year:
        stmt = stmt.where(or_(extract("year", LeaveRequest.start_date) == year,
                              extract("year", LeaveRequest.end_date) == year))
    if employee_id:
        stmt = stmt.where(LeaveRequest.employee_id == employee_id)
    reqs = db.scalars(stmt.order_by(LeaveRequest.start_date.desc(), LeaveRequest.id.desc()).limit(500)).unique().all()
    return to_out(db, user, list(reqs), today)


@router.get("/requests/{request_id}", response_model=LeaveOut)
def get_request(request_id: int, user: CurrentUser, db: DB, today: Today):
    req = db.get(LeaveRequest, request_id)
    if req is None or not permissions.can_view_leave(user, req):
        raise Forbidden()
    return to_out(db, user, [req], today)[0]


@router.post("/requests/{request_id}/approve", response_model=LeaveOut)
def approve(request_id: int, body: NoteIn, user: CurrentUser, db: DB, today: Today):
    req = service.decide(db, user, request_id, True, body.note.strip())
    return to_out(db, user, [req], today)[0]


@router.post("/requests/{request_id}/reject", response_model=LeaveOut)
def reject(request_id: int, body: NoteIn, user: CurrentUser, db: DB, today: Today):
    req = service.decide(db, user, request_id, False, body.note.strip())
    return to_out(db, user, [req], today)[0]


@router.post("/requests/{request_id}/cancel", response_model=LeaveOut)
def cancel(request_id: int, body: NoteIn, user: CurrentUser, db: DB, today: Today):
    req = service.cancel(db, user, request_id, body.note.strip(), today)
    return to_out(db, user, [req], today)[0]
