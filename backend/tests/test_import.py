"""Excel import: the seed file, row-level errors, merge and replace modes, flexible headers."""

import io
from datetime import date

from openpyxl import Workbook
from sqlalchemy import select

from app.admin import importer, sheets
from app.config import REPO_DIR
from app.models import Employee, Holiday, LeaveRequest

HEAD = ["Employee Code", "Full Name", "Email", "Role", "Department", "Designation", "Manager Code",
        "Date of Joining", "Phone", "Status"]


def xlsx(rows, header=HEAD) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def upload(client, content, **form):
    data = {k: str(v).lower() if isinstance(v, bool) else v for k, v in form.items()}
    return client.post("/api/admin/import/employees", data=data,
                       files={"file": ("people.xlsx", content, "application/octet-stream")})


BASE = [
    ["A1", "Asha Admin", "asha@x.example", "HR Admin", "Human Resources", "HR", None, date(2020, 1, 1), "", "Active"],
    ["A2", "Mo Manager", "mo@x.example", "Manager", "Eng", "EM", "A1", date(2020, 1, 1), "", "Active"],
    ["A3", "Em Ployee", "em@x.example", "Employee", "Eng", "SE", "A2", date(2026, 7, 1), "", "Active"],
]


def test_supplied_seed_file_is_clean(db):
    content = (REPO_DIR / "seed" / "employees.xlsx").read_bytes()
    parsed = sheets.parse_employees(content, "employees.xlsx")
    plan = importer.plan_employee_import(db, parsed, "replace", False, None)
    assert plan.errors == []
    assert len(plan.creates) == 40
    roles = [c["role"] for c in plan.creates]
    assert roles.count("HR_ADMIN") == 2 and roles.count("MANAGER") == 6
    assert sum(1 for c in plan.creates if not c["is_active"]) == 1


def test_row_errors_are_reported_with_row_numbers_and_nothing_is_saved(as_, db):
    rows = BASE + [
        ["A4", "Dup Mail", "em@x.example", "Employee", "", "", "A2", date(2021, 1, 1), "", "Active"],
        ["A5", "No Boss", "nb@x.example", "Employee", "", "", "ZZ9", date(2021, 1, 1), "", "Active"],
        ["A6", "Bad Date", "bd@x.example", "Employee", "", "", "A2", "31-31-2021", "", "Active"],
        ["A7", "Bad Role", "br@x.example", "Boss", "", "", "A2", date(2021, 1, 1), "", "Active"],
        ["A8", "Loop One", "l1@x.example", "Manager", "", "", "A9", date(2021, 1, 1), "", "Active"],
        ["A9", "Loop Two", "l2@x.example", "Manager", "", "", "A8", date(2021, 1, 1), "", "Active"],
    ]
    r = upload(as_("hr"), xlsx(rows), mode="replace")
    plan = r.json()["plan"]
    msgs = {e["row"]: e["message"] for e in plan["errors"]}
    assert "used twice" in msgs[5]
    assert "'ZZ9' was not found" in msgs[6]
    assert "not a date" in msgs[7]
    assert "is not HR Admin, Manager or Employee" in msgs[8]
    assert any("reporting loop" in m for m in msgs.values())
    assert plan["can_apply"] is False
    before = db.scalar(select(Employee.id).limit(1))
    r = upload(as_("hr"), xlsx(rows), mode="replace", apply=True, confirm="REPLACE")
    assert r.status_code == 400
    assert db.scalar(select(Employee.id).limit(1)) == before


def test_replace_mode_needs_confirmation_then_loads_fresh(as_, db):
    assert upload(as_("hr"), xlsx(BASE), mode="replace", apply=True).status_code == 400
    r = upload(as_("hr"), xlsx(BASE), mode="replace", apply=True, confirm="REPLACE")
    assert r.status_code == 200 and r.json()["logged_out"] is True
    db.expire_all()
    names = sorted(db.scalars(select(Employee.name)).all())
    assert names == ["Asha Admin", "Em Ployee", "Mo Manager"]
    assert as_("hr").get("/api/auth/me").status_code == 401  # everyone logged out


def test_merge_updates_adds_and_deactivates(as_, db, org):
    hr = as_("hr")
    emp = org["emp"]
    as_("emp").post("/api/leave/requests", json={"type": "CASUAL", "start_date": "2027-04-05", "end_date": "2027-04-05"})
    rows = [
        [org["hr"].code, org["hr"].name, org["hr"].email, "HR Admin", "HR", "", None, date(2020, 1, 6), "", "Active"],
        [org["mgr"].code, org["mgr"].name, org["mgr"].email, "Manager", "Engineering", "Lead", org["hr"].code,
         date(2020, 1, 6), "", "Active"],
        [emp.code, "Eve Renamed", emp.email, "Employee", "Engineering", "Tester", org["mgr"].code,
         date(2020, 1, 6), "", "Inactive"],
        ["", "Neil New", "neil@test.example", "Employee", "Engineering", "SE", org["mgr"].code,
         "05-01-2027", "", "Active"],
    ]
    preview = upload(hr, xlsx(rows), mode="merge").json()["plan"]
    assert preview["errors"] == []
    assert [c["name"] for c in preview["creates"]] == ["Neil New"]
    assert any(w["message"].startswith("'05-01-2027' was read as day-month-year") for w in preview["warnings"])
    eve = next(u for u in preview["updates"] if u["code"] == emp.code)
    assert eve["changes"]["name"] == ["Eve Employee", "Eve Renamed"]
    assert eve["changes"]["is_active"] == [True, False]
    assert any("not in the file" in w["message"] for w in preview["warnings"])

    r = upload(hr, xlsx(rows), mode="merge", apply=True)
    assert r.status_code == 200, r.text
    db.expire_all()
    assert db.get(Employee, emp.id).is_active is False
    assert db.scalar(select(LeaveRequest.status).where(LeaveRequest.employee_id == emp.id)) == "CANCELLED"
    neil = db.scalar(select(Employee).where(Employee.email == "neil@test.example"))
    assert neil.joined_on == date(2027, 1, 5) and neil.code.startswith("NW")
    assert as_("emp").get("/api/auth/me").status_code == 401


def test_merge_cannot_remove_own_hr_access(as_, org):
    rows = [[org["hr"].code, org["hr"].name, org["hr"].email, "Employee", "", "", None, date(2020, 1, 6), "", "Active"]]
    plan = upload(as_("hr"), xlsx(rows), mode="merge").json()["plan"]
    assert any("remove your own HR admin access" in e["message"] for e in plan["errors"])


def test_flexible_headers_and_derived_roles(db):
    header = ["Emp ID", "First Name", "Last Name", "Email ID", "Dept", "DOJ", "Reporting Manager"]
    rows = [
        ["E1", "Rita", "Root", "rita@y.example", "Human Resources", "2019-04-01", ""],
        ["E2", "Ben", "Boss", "ben@y.example", "Sales", "01/02/2020", "Rita Root"],
        ["E3", "Sam", "Staff", "sam@y.example", "Sales", "15-08-2023", "ben@y.example"],
    ]
    parsed = sheets.parse_employees(xlsx(rows, header), "f.xlsx")
    assert parsed.role_column is False
    plan = importer.plan_employee_import(db, parsed, "replace", False, None)
    assert plan.errors == []
    roles = {c["name"]: c["role"] for c in plan.creates}
    assert roles == {"Rita Root": "HR_ADMIN", "Ben Boss": "MANAGER", "Sam Staff": "EMPLOYEE"}
    assert {c["name"]: c["manager"] for c in plan.creates}["Sam Staff"] == "E2"


def test_wrong_file_types_get_clear_messages(as_):
    r = as_("hr").post("/api/admin/import/employees", data={"mode": "merge"},
                       files={"file": ("old.xls", b"junk", "application/vnd.ms-excel")})
    assert r.status_code == 400 and "save it as .xlsx" in r.json()["detail"]
    r = upload(as_("hr"), xlsx([["x"]], header=["Nothing", "Useful"]), mode="merge")
    assert r.status_code == 400 and "No header row found" in r.json()["detail"]


def test_holiday_import_replaces_the_years_in_the_file(as_, db, holidays):
    wb = Workbook()
    ws = wb.active
    ws.append(["Date", "Holiday"])
    ws.append([date(2027, 1, 26), "Republic Day"])
    ws.append([date(2027, 11, 8), "Bhai Dooj"])
    ws.append(["2028-01-26", "Republic Day"])
    buf = io.BytesIO()
    wb.save(buf)
    files = {"file": ("h.xlsx", buf.getvalue(), "application/octet-stream")}
    plan = as_("hr").post("/api/admin/import/holidays", data={"apply": "false"}, files=files).json()["plan"]
    assert plan["years"] == [2027, 2028]
    assert len(plan["removed"]) == 9 and len(plan["added"]) == 2
    r = as_("hr").post("/api/admin/import/holidays", data={"apply": "true"}, files=files)
    assert r.status_code == 200
    db.expire_all()
    assert len(db.scalars(select(Holiday)).all()) == 3


def test_export_round_trips_into_merge_without_changes(as_, org):
    content = as_("hr").get("/api/admin/export/employees").content
    plan = upload(as_("hr"), content, mode="merge").json()["plan"]
    assert plan["errors"] == [] and plan["creates"] == [] and plan["updates"] == []
    assert plan["unchanged"] == 7


def test_merge_never_changes_fields_whose_column_is_missing(as_, db, org):
    """Found by checking the import screen: a file without a Designation column wiped it."""
    hr = as_("hr")
    hr.post(f"/api/employees/{org['emp2'].id}/deactivate")
    header = ["Employee Code", "Full Name", "Email", "Date of Joining"]
    rows = [[e.code, e.name, e.email, e.joined_on] for e in (org["hr"], org["mgr"], org["emp"], org["emp2"])]
    rows[2][1] = "Eve Renamed"
    plan = upload(hr, xlsx(rows, header), mode="merge").json()["plan"]
    assert plan["errors"] == []
    assert [u["changes"] for u in plan["updates"]] == [{"name": ["Eve Employee", "Eve Renamed"]}]
    assert any("no Department, Designation, Manager, Status, Phone column" in w["message"] for w in plan["warnings"])
    assert upload(hr, xlsx(rows, header), mode="merge", apply=True).status_code == 200
    db.expire_all()
    eve, eli = db.get(Employee, org["emp"].id), db.get(Employee, org["emp2"].id)
    assert (eve.name, eve.designation, eve.manager_id) == ("Eve Renamed", "Tester", org["mgr"].id)
    assert eli.is_active is False  # still deactivated
