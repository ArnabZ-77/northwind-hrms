"""HR-admin-only data management: spreadsheet imports, exports, document uploads, audit log.
Every route calls require_hr, so the screens being hidden from others is not the only guard."""

import io
from typing import Literal

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import select
from sqlalchemy.orm import aliased

from app import audit, permissions
from app.admin import importer, sheets
from app.ai.documents import DocumentError
from app.ai.store import MAX_PDF_BYTES, add_document
from app.deps import DB, CurrentUser
from app.errors import BadRequest, Forbidden
from app.models import AuditLog, Document, DocumentKind, Employee, Holiday

router = APIRouter(prefix="/api/admin", tags=["admin"])
MAX_SHEET_BYTES = 5 * 1024 * 1024
ROLE_LABEL = {"HR_ADMIN": "HR Admin", "MANAGER": "Manager", "EMPLOYEE": "Employee"}


async def _read(upload: UploadFile, limit: int) -> bytes:
    content = await upload.read(limit + 1)
    if len(content) > limit:
        raise BadRequest(f"The file is larger than {limit // (1024 * 1024)} MB.")
    if not content:
        raise BadRequest("The uploaded file is empty.")
    return content


def _parse(fn, content: bytes, filename: str):
    try:
        return fn(content, filename)
    except sheets.SheetError as e:
        raise BadRequest(str(e)) from None


@router.post("/import/employees")
async def import_employees(
    user: CurrentUser, db: DB,
    file: UploadFile = File(...),
    mode: Literal["merge", "replace"] = Form("merge"),
    deactivate_missing: bool = Form(False),
    apply: bool = Form(False),
    confirm: str = Form(""),
):
    """apply=false returns the plan (a preview). apply=true re-checks the same file and saves it."""
    permissions.require_hr(user)
    content = await _read(file, MAX_SHEET_BYTES)
    parsed = _parse(sheets.parse_employees, content, file.filename or "")
    plan = importer.plan_employee_import(db, parsed, mode, deactivate_missing, user)
    if not apply:
        return {"applied": False, "plan": plan.public()}
    if mode == "replace" and confirm.strip().upper() != "REPLACE":
        raise BadRequest("Type REPLACE to confirm that all current employee data should be deleted.")
    summary = importer.apply_employee_plan(db, plan, user)
    return {"applied": True, "summary": summary, "plan": plan.public(), "logged_out": mode == "replace"}


@router.post("/import/holidays")
async def import_holidays(user: CurrentUser, db: DB, file: UploadFile = File(...), apply: bool = Form(False)):
    permissions.require_hr(user)
    content = await _read(file, MAX_SHEET_BYTES)
    parsed = _parse(sheets.parse_holidays, content, file.filename or "")
    if not apply:
        return {"applied": False, "plan": importer.plan_holiday_import(db, parsed)}
    return {"applied": True, "summary": importer.apply_holiday_import(db, parsed, user)}


def _xlsx_response(wb: Workbook, filename: str) -> StreamingResponse:
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


EXPORT_HEADERS = ["Employee Code", "Full Name", "Email", "Role", "Department", "Designation", "Manager Code",
                  "Date of Joining", "Phone", "Status"]


def _header(ws):
    ws.append(EXPORT_HEADERS)
    for i, cell in enumerate(ws[1], start=1):
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3A5F")
        ws.column_dimensions[cell.column_letter].width = [15, 22, 38, 12, 22, 28, 15, 16, 18, 10][i - 1]


@router.get("/export/employees")
def export_employees(user: CurrentUser, db: DB):
    """The current employee list in the same layout the import reads, for round-trip editing."""
    permissions.require_hr(user)
    wb = Workbook()
    ws = wb.active
    ws.title = "Employees"
    _header(ws)
    mgr = aliased(Employee)
    rows = db.execute(select(Employee, mgr.code).outerjoin(mgr, mgr.id == Employee.manager_id)
                      .order_by(Employee.code)).unique().all()
    for e, mgr_code in rows:
        ws.append([e.code, e.name, e.email, ROLE_LABEL.get(e.role, e.role), e.department, e.designation,
                   mgr_code, e.joined_on, e.phone, "Active" if e.is_active else "Inactive"])
        ws.cell(row=ws.max_row, column=8).number_format = "yyyy-mm-dd"
    return _xlsx_response(wb, "northwind_employees.xlsx")


@router.get("/template/employees")
def employee_template(user: CurrentUser):
    permissions.require_hr(user)
    wb = Workbook()
    ws = wb.active
    ws.title = "Employees"
    _header(ws)
    ws.append(["NW101", "Example Person", "example.person@northwindlabs.example", "Employee", "Engineering",
               "Software Engineer", "NW004", "2027-01-11", "+91 90000 00000", "Active"])
    return _xlsx_response(wb, "employee_template.xlsx")


@router.get("/export/holidays")
def export_holidays(user: CurrentUser, db: DB):
    permissions.require_hr(user)
    wb = Workbook()
    ws = wb.active
    ws.title = "Holidays"
    ws.append(["Date", "Holiday", "Day"])
    for h in db.scalars(select(Holiday).order_by(Holiday.date)).all():
        ws.append([h.date, h.name, h.date.strftime("%A")])
        ws.cell(row=ws.max_row, column=1).number_format = "yyyy-mm-dd"
    return _xlsx_response(wb, "northwind_holidays.xlsx")


@router.get("/documents")
def list_documents(user: CurrentUser, db: DB):
    permissions.require_hr(user)
    docs = db.scalars(select(Document).where(Document.is_active).order_by(Document.kind, Document.title)).all()
    return [{"id": d.id, "kind": d.kind, "title": d.title, "filename": d.filename, "pages": d.page_count,
             "lines": d.text.count("\n") + 1, "created_at": d.created_at} for d in docs]


@router.post("/documents", status_code=201)
async def upload_document(user: CurrentUser, db: DB, file: UploadFile = File(...),
                          kind: DocumentKind = Form(...), title: str = Form("")):
    permissions.require_hr(user)
    if not (file.filename or "").lower().endswith(".pdf"):
        raise BadRequest("Upload a PDF file.")
    content = await _read(file, MAX_PDF_BYTES)
    try:
        doc = add_document(db, kind, file.filename or "document.pdf", content, title.strip() or None, user.id)
    except DocumentError as e:
        raise BadRequest(str(e)) from None
    audit.record(db, user.id, "document.upload", "document", doc.id, None,
                 {"kind": doc.kind, "title": doc.title, "filename": doc.filename})
    db.commit()
    return {"id": doc.id, "kind": doc.kind, "title": doc.title, "filename": doc.filename, "pages": doc.page_count}


@router.delete("/documents/{document_id}", status_code=204)
def remove_document(document_id: int, user: CurrentUser, db: DB):
    permissions.require_hr(user)
    doc = db.get(Document, document_id)
    if doc is None or not doc.is_active:
        raise Forbidden()
    if doc.kind != DocumentKind.RESUME:
        raise BadRequest("The policy and job description can be replaced by uploading a new file, not removed.")
    doc.is_active = False
    audit.record(db, user.id, "document.remove", "document", doc.id, {"title": doc.title}, None)
    db.commit()


@router.get("/audit")
def audit_log(user: CurrentUser, db: DB, limit: int = Query(default=100, ge=1, le=500)):
    permissions.require_hr(user)
    actor = aliased(Employee)
    rows = db.execute(select(AuditLog, actor.name).outerjoin(actor, actor.id == AuditLog.actor_id)
                      .order_by(AuditLog.id.desc()).limit(limit)).all()
    return [{"id": a.id, "actor": name, "action": a.action, "entity": a.entity, "entity_id": a.entity_id,
             "before": a.before, "after": a.after, "created_at": a.created_at} for a, name in rows]
