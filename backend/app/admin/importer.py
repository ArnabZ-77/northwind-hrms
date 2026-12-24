"""Turn a parsed spreadsheet into a checked plan, then apply it in one transaction.

Two modes:
- merge   : match people by Employee Code (or email when the code is blank),
            update what changed, add new people, and optionally deactivate
            people missing from the file. History is kept.
- replace : delete every employee, leave request, attendance mark and session,
            then load the file as a fresh start. Holidays and documents stay.

The plan is always computed first and shown to the admin. Apply recomputes it
from the same file and refuses to save anything if there is any error.
"""

import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app import audit
from app.admin.sheets import EmployeeRow, HolidayRow, ParsedSheet, _key
from app.config import get_settings
from app.errors import BadRequest
from app.models import (
    AIRun,
    Attendance,
    AuditLog,
    Document,
    Employee,
    Holiday,
    LeaveDay,
    LeaveRequest,
    LeaveStatus,
    Role,
    SessionToken,
)
from app.security import end_all_sessions, hash_password

HR_DEPARTMENTS = {"hr", "humanresources", "peopleops", "people", "peopleoperations", "humanresource"}
MANAGER_ROLES = {Role.MANAGER.value, Role.HR_ADMIN.value}
COMPARED = ("name", "email", "role", "department", "designation", "manager", "joined_on", "phone", "is_active")


@dataclass
class Node:
    key: str
    code: str
    name: str
    email: str
    role: str
    is_active: bool
    joined_on: date
    manager_key: str | None
    row: int | None = None            # spreadsheet row, None for people only in the database
    existing_id: int | None = None
    data: EmployeeRow | None = None


@dataclass
class EmployeePlan:
    mode: str
    sheet: str
    columns: dict
    rows_read: int
    creates: list[dict] = field(default_factory=list)
    updates: list[dict] = field(default_factory=list)
    unchanged: int = 0
    deactivations: list[dict] = field(default_factory=list)
    reactivations: list[dict] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    nodes: dict = field(default_factory=dict, repr=False)

    @property
    def can_apply(self) -> bool:
        return not self.errors

    def public(self) -> dict:
        d = asdict(self)
        d.pop("nodes", None)
        d["can_apply"] = self.can_apply
        d["errors"].sort(key=lambda e: (e["row"] is None, e["row"] or 0))
        return d


def _err(plan: EmployeePlan, row: int | None, msg: str):
    plan.errors.append({"row": row, "message": msg})


def _warn(plan: EmployeePlan, row: int | None, msg: str):
    plan.warnings.append({"row": row, "message": msg})


def _next_codes(existing: set[str], n: int) -> list[str]:
    nums = [int(m.group(1)) for c in existing if (m := re.fullmatch(r"NW(\d+)", c))]
    start = (max(nums) if nums else 0) + 1
    return [f"NW{start + i:03d}" for i in range(n)]


def plan_employee_import(db: Session, parsed: ParsedSheet, mode: str, deactivate_missing: bool,
                         actor: Employee | None) -> EmployeePlan:
    if mode not in ("merge", "replace"):
        raise BadRequest("mode must be merge or replace")
    plan = EmployeePlan(mode=mode, sheet=parsed.sheet, columns=parsed.columns,
                        rows_read=len(parsed.rows) + len(parsed.errors))
    for e in parsed.errors:
        _err(plan, e.row, e.message)
    for w in parsed.warnings:
        _warn(plan, w.row, w.message)

    db_people: list[Employee] = db.scalars(select(Employee)).unique().all() if mode == "merge" else []
    by_code = {e.code.upper(): e for e in db_people}
    by_email = {e.email: e for e in db_people}
    by_id = {e.id: e for e in db_people}

    # 1. Validate emails, drop in-sheet duplicates, match to existing people.
    rows: list[EmployeeRow] = []
    seen_code: dict[str, int] = {}
    seen_email: dict[str, int] = {}
    matched: dict[int, Employee | None] = {}
    for r in parsed.rows:
        try:
            r.email = validate_email(r.email, check_deliverability=False).normalized.lower()
        except EmailNotValidError as e:
            _err(plan, r.row, f"email '{r.email}' is not valid ({e})")
            continue
        if r.code and r.code in seen_code:
            _err(plan, r.row, f"employee code {r.code} is used twice (also row {seen_code[r.code]})")
            continue
        if r.email in seen_email:
            _err(plan, r.row, f"email {r.email} is used twice (also row {seen_email[r.email]})")
            continue
        existing = by_code.get(r.code) if r.code else by_email.get(r.email)
        email_owner = by_email.get(r.email)
        if email_owner is not None and existing is not None and email_owner.id != existing.id:
            _err(plan, r.row, f"email {r.email} already belongs to {email_owner.name} ({email_owner.code})")
            continue
        if existing is None and email_owner is not None:
            _err(plan, r.row, f"email {r.email} already belongs to {email_owner.name} ({email_owner.code}), "
                              f"but this row has code {r.code}. Use their code or a different email.")
            continue
        if existing is not None and not r.code:
            r.code = existing.code
        if r.code:
            seen_code[r.code] = r.row
        seen_email[r.email] = r.row
        matched[r.row] = existing
        rows.append(r)

    # 2. Codes for new people without one.
    missing_code = [r for r in rows if not r.code]
    for r, code in zip(missing_code, _next_codes(set(by_code) | set(seen_code), len(missing_code))):
        r.code = code
        _warn(plan, r.row, f"no employee code given; {r.name} will get {code}")

    # A column the file does not have never changes that field for people already here
    # (a sheet without a Status column must not reactivate anyone, one without a
    # Manager column must not clear reporting lines).
    present = set(parsed.columns)
    if "first_name" in present:
        present.add("name")
    kept = [label for f, label in (("department", "Department"), ("designation", "Designation"),
                                   ("manager", "Manager"), ("status", "Status"), ("phone", "Phone"))
            if f not in present]
    if mode == "merge" and kept and any(matched[r.row] for r in rows):
        _warn(plan, None, f"The file has no {', '.join(kept)} column, so those stay as they are for people "
                          "already in the portal.")
    for r in rows:
        existing = matched[r.row]
        if existing is None:
            continue
        if "department" not in present:
            r.department = existing.department
        if "designation" not in present:
            r.designation = existing.designation
        if "status" not in present:
            r.is_active = existing.is_active

    # 3. Build the final organisation: sheet rows plus (merge) people only in the database.
    nodes: dict[str, Node] = {}
    id_to_key: dict[int, str] = {}
    for r in rows:
        existing = matched[r.row]
        key = f"s{r.row}"
        nodes[key] = Node(key=key, code=r.code, name=r.name, email=r.email, role=r.role or "",
                          is_active=r.is_active, joined_on=r.joined_on, manager_key=None, row=r.row,
                          existing_id=existing.id if existing else None, data=r)
        if existing:
            id_to_key[existing.id] = key
    for e in db_people:
        if e.id in id_to_key:
            continue
        key = f"d{e.id}"
        id_to_key[e.id] = key
        nodes[key] = Node(key=key, code=e.code, name=e.name, email=e.email, role=e.role,
                          is_active=e.is_active and not deactivate_missing, joined_on=e.joined_on,
                          manager_key=None, existing_id=e.id)
    for e in db_people:
        node = nodes[id_to_key[e.id]]
        if e.manager_id is not None and (node.row is None or "manager" not in present):
            node.manager_key = id_to_key.get(e.manager_id)

    # 4. Resolve each row's manager reference: code, then email, then exact unique name.
    sheet_nodes = [n for n in nodes.values() if n.row is not None]
    code_idx = {n.code.upper(): n.key for n in nodes.values()}
    email_idx = {n.email: n.key for n in nodes.values()}
    name_idx: dict[str, list[str]] = {}
    for n in nodes.values():
        name_idx.setdefault(n.name.casefold(), []).append(n.key)
    for n in sheet_nodes:
        ref = n.data.manager_ref.strip()
        if not ref:
            continue
        key = code_idx.get(ref.upper()) or email_idx.get(ref.lower())
        if key is None:
            candidates = name_idx.get(ref.casefold(), [])
            if len(candidates) > 1:
                _err(plan, n.row, f"manager '{ref}' matches more than one person; use their employee code")
                continue
            key = candidates[0] if candidates else None
        if key is None:
            _err(plan, n.row, f"manager '{ref}' was not found in the file"
                              + (" or among current employees" if mode == "merge" else ""))
            continue
        if key == n.key:
            _err(plan, n.row, "a person cannot be their own manager")
            continue
        n.manager_key = key

    # 5. Roles: from the Role column, or derived when the file has none.
    has_reports = {n.manager_key for n in nodes.values() if n.manager_key and n.is_active}
    derived = []
    for n in sheet_nodes:
        if n.role:
            continue
        existing = by_id.get(n.existing_id) if n.existing_id else None
        if existing is not None:
            n.role = existing.role
        elif _key(n.data.department) in HR_DEPARTMENTS:
            n.role = Role.HR_ADMIN.value
        elif n.key in has_reports:
            n.role = Role.MANAGER.value
        else:
            n.role = Role.EMPLOYEE.value
        derived.append(n)
    if derived:
        _warn(plan, None, f"The file has no Role column, so roles were worked out for {len(derived)} people: "
                          "HR department -> HR Admin, people with reports -> Manager, everyone else -> Employee. "
                          "Check them in the list below.")

    # 6. Whole-organisation checks on the final state.
    for n in nodes.values():
        if not n.manager_key:
            continue
        m = nodes[n.manager_key]
        if n.is_active and m.role not in MANAGER_ROLES:
            where = m.row if m.row is not None else n.row
            _err(plan, where, f"{m.name} manages {n.name} but has the role Employee; set their role to "
                              "Manager or HR Admin")
        if n.is_active and not m.is_active:
            _warn(plan, n.row, f"{n.name} reports to {m.name}, who is inactive. HR will decide their leave "
                               "until a new manager is assigned.")
    reported_loops = set()
    for n in nodes.values():
        chain, cursor = [], n
        while cursor.manager_key and cursor.key not in chain:
            chain.append(cursor.key)
            cursor = nodes[cursor.manager_key]
        if cursor.key in chain:
            loop = chain[chain.index(cursor.key):]
            sig = frozenset(loop)
            if sig not in reported_loops:
                reported_loops.add(sig)
                names = " -> ".join(nodes[k].name for k in loop + [cursor.key])
                first_row = min((nodes[k].row for k in loop if nodes[k].row is not None), default=None)
                _err(plan, first_row, f"reporting loop: {names}")
    if not any(n.is_active and n.role == Role.HR_ADMIN for n in nodes.values()):
        _err(plan, None, "After this import there would be no active HR admin. Give at least one active "
                         "person the role HR Admin.")
    if actor is not None and mode == "merge":
        me = nodes.get(id_to_key.get(actor.id, ""))
        if me is None or not me.is_active or me.role != Role.HR_ADMIN:
            _err(plan, me.row if me else None, f"This import would remove your own HR admin access "
                                               f"({actor.name}). Another HR admin must do that.")

    # 7. Describe the changes.
    for n in sheet_nodes:
        mgr = nodes[n.manager_key] if n.manager_key else None
        new = {"name": n.name, "email": n.email, "role": n.role, "department": n.data.department,
               "designation": n.data.designation, "manager": mgr.code if mgr else None,
               "joined_on": n.joined_on.isoformat(), "phone": n.data.phone, "is_active": n.is_active}
        if n.existing_id is None:
            plan.creates.append({"row": n.row, "code": n.code, **new})
            continue
        e = by_id[n.existing_id]
        old = {"name": e.name, "email": e.email, "role": e.role, "department": e.department,
               "designation": e.designation, "manager": e.manager.code if e.manager else None,
               "joined_on": e.joined_on.isoformat(), "phone": e.phone, "is_active": e.is_active}
        if not n.data.phone:
            new["phone"] = old["phone"]  # a blank cell never wipes a number the person entered
        changes = {k: [old[k], new[k]] for k in COMPARED if old[k] != new[k]}
        if not changes:
            plan.unchanged += 1
            continue
        if "joined_on" in changes and n.joined_on > e.joined_on:
            clash = db.scalar(select(func.count()).select_from(LeaveDay).join(LeaveRequest).where(
                LeaveRequest.employee_id == e.id, LeaveRequest.status.in_([LeaveStatus.PENDING, LeaveStatus.APPROVED]),
                LeaveDay.date < n.joined_on)) or db.scalar(select(func.count()).select_from(Attendance).where(
                    Attendance.employee_id == e.id, Attendance.date < n.joined_on))
            if clash:
                _err(plan, n.row, f"{e.name} has leave or attendance before the new joining date "
                                  f"{n.joined_on.isoformat()}")
        plan.updates.append({"row": n.row, "code": n.code, "name": n.name, "changes": changes})
        if e.is_active and not n.is_active:
            plan.deactivations.append({"code": e.code, "name": e.name, "reason": "marked Inactive in the file"})
        if not e.is_active and n.is_active:
            plan.reactivations.append({"code": e.code, "name": e.name})
    if mode == "merge":
        for n in nodes.values():
            if n.row is None and deactivate_missing:
                e = by_id[n.existing_id]
                if e.is_active:
                    plan.deactivations.append({"code": e.code, "name": e.name, "reason": "not in the file"})
        missing_active = [n for n in nodes.values() if n.row is None and by_id[n.existing_id].is_active]
        if missing_active and not deactivate_missing:
            _warn(plan, None, f"{len(missing_active)} current employee(s) are not in the file and will be left "
                              "unchanged. Tick 'Deactivate people missing from the file' to deactivate them.")
    else:
        current = db.scalar(select(func.count()).select_from(Employee)) or 0
        if current:
            _warn(plan, None, f"Replace mode deletes all {current} current employees with their leave requests, "
                              "attendance and sessions, then loads this file. Everyone, including you, will be "
                              "logged out. New accounts use the default password.")
    if plan.creates:
        _warn(plan, None, f"{len(plan.creates)} new account(s) will be created with the default password set "
                          "by SEED_PASSWORD. Ask them to change it after logging in.")
    plan.nodes = nodes
    return plan


def apply_employee_plan(db: Session, plan: EmployeePlan, actor: Employee | None) -> dict:
    if not plan.can_apply:
        raise BadRequest("The file has errors; nothing was saved. Fix the rows listed and upload again.")
    now = datetime.now(timezone.utc)
    default_hash = None

    if plan.mode == "replace":
        db.execute(delete(SessionToken))
        db.execute(delete(LeaveDay))
        db.execute(delete(LeaveRequest))
        db.execute(delete(Attendance))
        db.execute(delete(AuditLog))
        db.execute(update(AIRun).values(actor_id=None))
        db.execute(update(Document).values(uploaded_by=None))
        db.execute(update(Employee).values(manager_id=None))
        db.execute(delete(Employee))
        db.flush()

    key_to_id: dict[str, int] = {}
    for n in plan.nodes.values():
        if n.row is None:
            key_to_id[n.key] = n.existing_id
            continue
        r = n.data
        if n.existing_id is None:
            if default_hash is None:
                default_hash = hash_password(get_settings().seed_password)
            e = Employee(code=n.code, name=n.name, email=n.email, role=n.role, department=r.department,
                         designation=r.designation, joined_on=n.joined_on, is_active=n.is_active,
                         password_hash=default_hash, phone=r.phone, address=r.address or "",
                         emergency_contact=r.emergency_contact or "")
            db.add(e)
        else:
            e = db.get(Employee, n.existing_id)
            e.code, e.name, e.email, e.role = n.code, n.name, n.email, n.role
            e.department, e.designation, e.joined_on = r.department, r.designation, n.joined_on
            if r.phone:
                e.phone = r.phone
            if r.address:
                e.address = r.address
            if r.emergency_contact:
                e.emergency_contact = r.emergency_contact
        db.flush()
        key_to_id[n.key] = e.id

    deactivated = 0
    for n in plan.nodes.values():
        e = db.get(Employee, key_to_id[n.key])
        e.manager_id = key_to_id[n.manager_key] if n.manager_key else None
        if e.is_active and not n.is_active:
            db.execute(update(LeaveRequest).where(
                LeaveRequest.employee_id == e.id, LeaveRequest.status == LeaveStatus.PENDING).values(
                status=LeaveStatus.CANCELLED, cancelled_by=actor.id if actor else None, cancelled_at=now,
                decision_note="Cancelled automatically: employee deactivated by import."))
            end_all_sessions(db, e.id)
            deactivated += 1
        e.is_active = n.is_active
    db.flush()

    summary = {"mode": plan.mode, "created": len(plan.creates), "updated": len(plan.updates),
               "unchanged": plan.unchanged, "deactivated": deactivated,
               "reactivated": len(plan.reactivations)}
    audit.record(db, actor.id if actor and plan.mode == "merge" else None, f"import.employees.{plan.mode}",
                 "employees", None, None, summary)
    db.commit()
    return summary


# Holidays --------------------------------------------------------------------

def plan_holiday_import(db: Session, parsed: ParsedSheet) -> dict:
    rows: list[HolidayRow] = parsed.rows
    years = sorted({r.date.year for r in rows})
    existing = db.scalars(select(Holiday).where(
        func.extract("year", Holiday.date).in_(years))).all() if years else []
    old = {h.date: h.name for h in existing}
    new = {r.date: r.name for r in rows}
    added = [{"date": d.isoformat(), "name": n} for d, n in sorted(new.items()) if d not in old]
    removed = [{"date": d.isoformat(), "name": n} for d, n in sorted(old.items()) if d not in new]
    renamed = [{"date": d.isoformat(), "old": old[d], "name": n} for d, n in sorted(new.items())
               if d in old and old[d] != n]
    warnings = [{"row": w.row, "message": w.message} for w in parsed.warnings]
    changed_dates = [date.fromisoformat(x["date"]) for x in added + removed]
    if changed_dates:
        affected = db.scalar(select(func.count(func.distinct(LeaveRequest.id))).join(LeaveDay).where(
            LeaveRequest.status.in_([LeaveStatus.PENDING, LeaveStatus.APPROVED]),
            LeaveRequest.start_date <= max(changed_dates), LeaveRequest.end_date >= min(changed_dates)))
        if affected:
            warnings.append({"row": None, "message": f"{affected} pending or approved leave request(s) fall in "
                             "the affected dates. They keep the days already charged; only new requests use the "
                             "new list."})
    return {
        "sheet": parsed.sheet, "columns": parsed.columns, "years": years, "rows_read": len(rows) + len(parsed.errors),
        "added": added, "removed": removed, "renamed": renamed,
        "unchanged": sum(1 for d in new if d in old and old[d] == new[d]),
        "errors": [{"row": e.row, "message": e.message} for e in parsed.errors],
        "warnings": warnings, "can_apply": not parsed.errors and bool(rows),
    }


def apply_holiday_import(db: Session, parsed: ParsedSheet, actor: Employee | None) -> dict:
    plan = plan_holiday_import(db, parsed)
    if not plan["can_apply"]:
        raise BadRequest("The file has errors; nothing was saved. Fix the rows listed and upload again.")
    years = plan["years"]
    db.execute(delete(Holiday).where(func.extract("year", Holiday.date).in_(years)))
    for r in parsed.rows:
        db.add(Holiday(date=r.date, name=r.name))
    summary = {"years": years, "added": len(plan["added"]), "removed": len(plan["removed"]),
               "renamed": len(plan["renamed"]), "total": len(parsed.rows)}
    audit.record(db, actor.id if actor else None, "import.holidays", "holidays", None, None, summary)
    db.commit()
    return summary
