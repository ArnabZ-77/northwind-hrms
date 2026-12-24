"""Server-side access checks: plan tests 12 and 14, plus the hand checks from the plan."""

from datetime import date

from fastapi.testclient import TestClient

from app.main import app
from app.models import Employee, LeaveRequest
from tests.conftest import PASSWORD


# 12. An employee opens or edits another person's record: 403 for both.
def test_employee_cannot_open_or_edit_another_record(as_, org):
    emp = as_("emp")
    other = org["emp2"].id
    r1 = emp.get(f"/api/employees/{other}")
    r2 = emp.patch(f"/api/employees/{other}", json={"phone": "+91 99999 99999"})
    assert r1.status_code == 403 and r2.status_code == 403
    # A non-existent ID looks exactly the same, so IDs cannot be probed.
    r3 = emp.get("/api/employees/999999")
    assert r3.status_code == 403 and r3.json() == r1.json()


def test_employee_lists_only_themselves(as_, org):
    rows = as_("emp").get("/api/employees", params={"status": "all"}).json()
    assert [r["id"] for r in rows] == [org["emp"].id]


def test_employee_cannot_raise_own_role(as_, db, org):
    r = as_("emp").patch(f"/api/employees/{org['emp'].id}", json={"role": "HR_ADMIN", "phone": "+91 12345 67890"})
    assert r.status_code == 422
    assert "role" in r.json()["detail"]
    db.expire_all()
    assert db.get(Employee, org["emp"].id).role == "EMPLOYEE"
    ok = as_("emp").patch(f"/api/employees/{org['emp'].id}", json={"phone": "+91 12345 67890"})
    assert ok.status_code == 200 and ok.json()["phone"] == "+91 12345 67890"


def test_manager_sees_basic_details_of_direct_reports_only(as_, org):
    mgr = as_("mgr")
    report = mgr.get(f"/api/employees/{org['emp'].id}").json()
    assert report["access"] == "basic" and report["phone"] is None
    assert mgr.get(f"/api/employees/{org['outsider'].id}").status_code == 403
    assert mgr.patch(f"/api/employees/{org['emp'].id}", json={"phone": "+91 11111 11111"}).status_code == 403
    ids = {r["id"] for r in mgr.get("/api/employees").json()}
    assert ids == {org["mgr"].id, org["emp"].id, org["emp2"].id}


def test_only_hr_can_create_deactivate_or_import(as_, org):
    body = {"name": "New Person", "email": "new@test.example", "joined_on": "2027-01-04", "password": "longenough1"}
    assert as_("mgr").post("/api/employees", json=body).status_code == 403
    assert as_("emp").post(f"/api/employees/{org['emp2'].id}/deactivate").status_code == 403
    assert as_("mgr").get("/api/admin/export/employees").status_code == 403
    assert as_("emp").get("/api/ai/screening").status_code == 403
    assert as_("hr").post("/api/employees", json=body).status_code == 201


def test_unauthenticated_requests_get_401():
    c = TestClient(app)
    for path in ("/api/employees", "/api/dashboard", "/api/leave/balance", "/api/auth/me"):
        assert c.get(path).status_code == 401


# 14. A deactivated employee's old session gets 401, and their history remains.
def test_deactivated_session_is_rejected_and_history_stays(as_, db, org):
    emp = as_("emp")
    req = emp.post("/api/leave/requests", json={"type": "CASUAL", "start_date": "2027-04-05",
                                                "end_date": "2027-04-05"}).json()["request"]
    r = as_("hr").post(f"/api/employees/{org['emp'].id}/deactivate")
    assert r.status_code == 200
    assert any("cancelled automatically" in w for w in r.json()["warnings"])
    assert emp.get("/api/auth/me").status_code == 401
    # History is kept and visible to HR.
    assert as_("hr").get(f"/api/employees/{org['emp'].id}").json()["is_active"] is False
    hist = as_("hr").get(f"/api/leave/requests/{req['id']}").json()
    assert hist["status"] == "CANCELLED"
    # And they cannot log in again.
    login = TestClient(app).post("/api/auth/login", json={"email": org["emp"].email, "password": PASSWORD})
    assert login.status_code == 403


def test_login_flow(org):
    c = TestClient(app)
    bad = c.post("/api/auth/login", json={"email": org["emp"].email, "password": "nope"})
    assert bad.status_code == 401 and bad.json()["detail"] == "Email or password is incorrect."
    unknown = c.post("/api/auth/login", json={"email": "ghost@test.example", "password": "nope"})
    assert unknown.json() == bad.json()
    ok = c.post("/api/auth/login", json={"email": org["emp"].email.upper(), "password": PASSWORD})
    assert ok.status_code == 200 and ok.json()["role"] == "EMPLOYEE"
    assert "httponly" in ok.headers["set-cookie"].lower()
    assert c.get("/api/auth/me").status_code == 200
    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401


def test_cannot_deactivate_last_hr_admin_or_self(as_, org):
    hr = as_("hr")
    assert hr.post(f"/api/employees/{org['hr'].id}/deactivate").status_code == 400  # self
    assert hr.post(f"/api/employees/{org['hr2'].id}/deactivate").status_code == 200
    # hr is now the last HR admin; hr2 is gone, so no one else can try - check via role change instead.
    r = hr.patch(f"/api/employees/{org['hr'].id}", json={"role": "EMPLOYEE"})
    assert r.status_code == 400 and "last active HR admin" in r.json()["detail"]


def test_manager_loops_are_rejected(as_, org):
    hr = as_("hr")
    # mgr reports to hr; making hr report to mgr would be a loop.
    r = hr.patch(f"/api/employees/{org['hr'].id}", json={"manager_id": org["mgr"].id})
    assert r.status_code == 400 and "reporting loop" in r.json()["detail"]
    r = hr.patch(f"/api/employees/{org['emp'].id}", json={"manager_id": org["emp2"].id})
    assert r.status_code == 400 and "role Employee" in r.json()["detail"]


def test_demoting_a_manager_with_reports_is_refused(as_, org):
    r = as_("hr").patch(f"/api/employees/{org['mgr'].id}", json={"role": "EMPLOYEE"})
    assert r.status_code == 400 and "direct report" in r.json()["detail"]


def test_login_is_rate_limited_after_repeated_failures(org):
    c = TestClient(app)
    for _ in range(8):
        assert c.post("/api/auth/login", json={"email": org["emp"].email, "password": "wrong"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": org["emp"].email, "password": PASSWORD})
    assert r.status_code == 429 and "Too many failed login attempts" in r.json()["detail"]
    # Other accounts are unaffected.
    assert c.post("/api/auth/login", json={"email": org["emp2"].email, "password": PASSWORD}).status_code == 200
