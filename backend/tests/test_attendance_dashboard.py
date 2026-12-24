from datetime import date

from tests.conftest import login_as, make_employee


def mark(client, status="PRESENT", **kw):
    return client.post("/api/attendance", json={"status": status, **{k: str(v) if isinstance(v, date) else v
                                                                      for k, v in kw.items()}})


def test_employee_marks_own_today_only(as_, org, clock):
    emp = as_("emp")
    assert mark(emp).status_code == 200
    assert mark(emp, "HALF_DAY").status_code == 200  # re-marking today replaces the status
    r = mark(emp, date=date(2027, 3, 31))
    assert r.status_code == 403 and "only mark your own attendance for today" in r.json()["detail"]
    assert mark(emp, employee_id=org["emp2"].id).status_code == 403


def test_hr_corrects_anyone_but_not_future_weekend_holiday_or_before_joining(db, as_, org, clock):
    hr = as_("hr")
    assert mark(hr, "ABSENT", employee_id=org["emp"].id, date=date(2027, 3, 31)).status_code == 200
    assert mark(hr, employee_id=org["emp"].id, date=date(2027, 4, 2)).json()["detail"] == \
        "Attendance cannot be marked for a future date."
    assert "weekend" in mark(hr, employee_id=org["emp"].id, date=date(2027, 3, 27)).json()["detail"]
    assert "holiday" in mark(hr, employee_id=org["emp"].id, date=date(2027, 3, 26)).json()["detail"]
    late = make_employee(db, "Lena Late", manager=org["mgr"], joined=date(2027, 3, 29))
    assert "joined on" in mark(hr, employee_id=late.id, date=date(2027, 3, 25)).json()["detail"]


def test_cannot_mark_attendance_on_approved_leave(as_, org, clock):
    req = as_("emp").post("/api/leave/requests", json={"type": "SICK", "start_date": "2027-03-31",
                                                       "end_date": "2027-03-31"}).json()["request"]
    as_("mgr").post(f"/api/leave/requests/{req['id']}/approve", json={})
    r = mark(as_("hr"), employee_id=org["emp"].id, date=date(2027, 3, 31))
    assert r.status_code == 409 and "approved sick leave" in r.json()["detail"]


def test_month_view_shows_weekends_holidays_and_leave_without_storing_them(as_, org, clock):
    emp = as_("emp")
    mark(emp)  # 1 Apr
    req = emp.post("/api/leave/requests", json={"type": "CASUAL", "start_date": "2027-03-25",
                                                "end_date": "2027-03-25"}).json()["request"]
    as_("mgr").post(f"/api/leave/requests/{req['id']}/approve", json={})
    march = emp.get("/api/attendance/month", params={"month": "2027-03"}).json()
    kinds = {d["date"]: d["kind"] for d in march["days"]}
    assert kinds["2027-03-25"] == "LEAVE"
    assert kinds["2027-03-26"] == "HOLIDAY"
    assert kinds["2027-03-27"] == "WEEKEND"
    assert kinds["2027-03-24"] == "NOT_MARKED"
    april = emp.get("/api/attendance/month", params={"month": "2027-04"}).json()
    assert april["days"][0]["kind"] == "PRESENT" and april["days"][1]["kind"] == "FUTURE"
    # A manager may view a direct report's month; an employee may not view a colleague's.
    assert as_("mgr").get("/api/attendance/month", params={"month": "2027-03", "employee_id": org["emp"].id}).status_code == 200
    assert as_("emp2").get("/api/attendance/month", params={"month": "2027-03", "employee_id": org["emp"].id}).status_code == 403


def test_dashboard_counts_not_marked_separately(as_, org, clock):
    mark(as_("emp"))
    mark(as_("emp2"), "HALF_DAY")
    d = as_("hr").get("/api/dashboard").json()
    assert d["scope"] == "company"
    assert d["headcount"]["active"] == 7
    a = d["attendance_today"]
    assert (a["present"], a["half_day"], a["absent"], a["not_marked"]) == (1, 1, 0, 5)
    team = as_("mgr").get("/api/dashboard").json()
    assert team["scope"] == "team" and team["headcount"]["active"] == 2
    assert team["attendance_today"]["not_marked"] == 0
    own = as_("emp").get("/api/dashboard").json()
    assert own["scope"] == "self" and own["headcount"]["active"] == 1


def test_dashboard_pending_approvals_are_scoped(as_, org):
    as_("emp").post("/api/leave/requests", json={"type": "CASUAL", "start_date": "2027-04-05", "end_date": "2027-04-05"})
    as_("outsider").post("/api/leave/requests", json={"type": "CASUAL", "start_date": "2027-04-05", "end_date": "2027-04-05"})
    assert as_("hr").get("/api/dashboard").json()["pending_approvals"]["count"] == 2
    assert as_("mgr").get("/api/dashboard").json()["pending_approvals"]["count"] == 1
    assert as_("other_mgr").get("/api/dashboard").json()["pending_approvals"]["count"] == 1


def test_weekend_dashboard_expects_nobody(as_, clock):
    clock.today = date(2027, 4, 3)  # Saturday
    a = as_("hr").get("/api/dashboard").json()["attendance_today"]
    assert a["expected"] == 0 and a["non_working_reason"] == "Weekend"
