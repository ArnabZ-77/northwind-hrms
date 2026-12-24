"""Leave API against real Postgres: plan tests 1, 2, 7-11, plus status rules and messages."""

import threading
from datetime import date

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import session_factory
from app.errors import AppError
from app.leave import service
from app.models import Employee
from tests.conftest import make_employee


def apply(client, start, end, kind="CASUAL", reason="test"):
    return client.post("/api/leave/requests", json={"type": kind, "start_date": str(start),
                                                    "end_date": str(end), "reason": reason})


def balance(client, kind="CASUAL", year=2027, employee_id=None):
    params = {"year": year} | ({"employee_id": employee_id} if employee_id else {})
    data = client.get("/api/leave/balance", params=params).json()
    return next(b for b in data["balances"] if b["type"] == kind)


# 1. Leave across a holiday weekend charges only working days.
def test_holiday_weekend_charges_only_working_days(as_):
    r = apply(as_("emp"), date(2027, 3, 25), date(2027, 3, 29))  # Thu..Mon, Fri 26 = Good Friday
    assert r.status_code == 201, r.text
    req = r.json()["request"]
    assert req["days"] == 2
    assert req["charged_dates"] == ["2027-03-25", "2027-03-29"]
    assert balance(as_("emp"))["pending"] == 2


def test_preview_explains_the_count(as_):
    p = as_("emp").post("/api/leave/preview", json={"type": "CASUAL", "start_date": "2027-03-25",
                                                    "end_date": "2027-03-29"}).json()
    assert p["ok"] is True
    assert p["summary"].startswith("5 calendar days, 2 charged")
    assert "Good Friday" in p["summary"]


# 2. Weekend-only request is refused.
def test_weekend_only_request_is_refused(as_):
    r = apply(as_("emp"), date(2027, 3, 27), date(2027, 3, 28))
    assert r.status_code == 400
    assert "weekend or a holiday" in r.json()["detail"]


def test_end_before_start_has_a_clear_message(as_):
    r = apply(as_("emp"), date(2027, 3, 29), date(2027, 3, 25))
    assert r.status_code == 400
    assert r.json()["detail"] == "The end date is before the start date."


def test_cannot_start_before_joining(db, as_, org, clock):
    late = make_employee(db, "Lou Late", manager=org["mgr"], joined=date(2027, 3, 1))
    from tests.conftest import login_as
    r = apply(login_as(db, late), date(2027, 2, 22), date(2027, 2, 23))
    assert r.status_code == 400
    assert "joining date" in r.json()["detail"]


# 4. New year: casual back to 1; 2026 stays frozen.
def test_new_year_balance(as_, clock):
    clock.today = date(2027, 1, 1)
    assert balance(as_("emp"), "CASUAL", 2027)["credited"] == 1
    assert balance(as_("emp"), "SICK", 2027)["credited"] == 8
    assert balance(as_("emp"), "CASUAL", 2026)["credited"] == 12


# 7. Overlap with pending, approved, rejected, cancelled: blocked, blocked, allowed, allowed.
def test_overlap_rules_by_status(as_):
    emp, mgr = as_("emp"), as_("mgr")
    first = apply(emp, date(2027, 3, 1), date(2027, 3, 2)).json()["request"]
    clash = apply(emp, date(2027, 3, 2), date(2027, 3, 3))
    assert clash.status_code == 409
    assert f"#{first['id']}" in clash.json()["detail"] and "pending" in clash.json()["detail"]

    assert mgr.post(f"/api/leave/requests/{first['id']}/approve", json={}).status_code == 200
    clash = apply(emp, date(2027, 3, 2), date(2027, 3, 3))
    assert clash.status_code == 409 and "approved" in clash.json()["detail"]

    second = apply(emp, date(2027, 3, 8), date(2027, 3, 8), kind="SICK").json()["request"]
    assert mgr.post(f"/api/leave/requests/{second['id']}/reject", json={"note": "busy week"}).status_code == 200
    assert apply(emp, date(2027, 3, 8), date(2027, 3, 8), kind="SICK").status_code == 201

    third = apply(emp, date(2027, 3, 15), date(2027, 3, 15)).json()["request"]
    assert emp.post(f"/api/leave/requests/{third['id']}/cancel", json={}).status_code == 200
    assert apply(emp, date(2027, 3, 15), date(2027, 3, 15)).status_code == 201


# 8. A single shared day is an overlap.
def test_single_shared_day_overlaps(as_):
    emp = as_("emp")
    assert apply(emp, date(2027, 3, 1), date(2027, 3, 3)).status_code == 201
    assert apply(emp, date(2027, 3, 3), date(2027, 3, 4), kind="SICK").status_code == 409


def test_database_guard_refuses_overlap_even_without_the_app(db, org):
    emp = org["emp"]
    sql = text("INSERT INTO leave_requests (employee_id, type, start_date, end_date, days, status) "
               "VALUES (:e, 'CASUAL', :s, :t, 1, :st)")
    db.execute(sql, {"e": emp.id, "s": date(2027, 6, 1), "t": date(2027, 6, 3), "st": "APPROVED"})
    db.commit()
    with pytest.raises(IntegrityError):
        db.execute(sql, {"e": emp.id, "s": date(2027, 6, 3), "t": date(2027, 6, 3), "st": "PENDING"})
        db.commit()
    db.rollback()
    # Rejected rows are outside the guard.
    db.execute(sql, {"e": emp.id, "s": date(2027, 6, 2), "t": date(2027, 6, 2), "st": "REJECTED"})
    db.commit()


# 9. Pending requests reserve balance.
def test_pending_request_reserves_balance(as_):
    emp = as_("emp")  # 1 Apr 2027: 4 casual credited
    assert apply(emp, date(2027, 4, 5), date(2027, 4, 7)).status_code == 201  # 3 days pending
    r = apply(emp, date(2027, 4, 12), date(2027, 4, 13))
    assert r.status_code == 400
    assert r.json()["detail"].startswith(
        "You asked for 2 casual days in 2027 but have 1 available (3 days held by pending requests).")
    assert apply(emp, date(2027, 4, 12), date(2027, 4, 12)).status_code == 201


def test_future_month_uses_only_days_credited_by_today(as_):
    r = apply(as_("emp"), date(2027, 9, 6), date(2027, 9, 10))  # 5 days in Sept; only 4 credited by 1 Apr
    assert r.status_code == 400
    assert "have 4 available" in r.json()["detail"]


def test_request_crossing_new_year_checks_each_year(as_, clock):
    clock.today = date(2027, 12, 20)
    r = apply(as_("emp"), date(2027, 12, 30), date(2028, 1, 4))
    assert r.status_code == 400
    assert "No casual leave for 2028 has been credited yet" in r.json()["detail"]
    p = as_("emp").post("/api/leave/preview", json={"type": "CASUAL", "start_date": "2027-12-30",
                                                    "end_date": "2028-01-04"}).json()
    assert {y["year"]: y["needed"] for y in p["by_year"]}[2027] == 2
    assert any("No holiday list is loaded for 2028" in w for w in p["warnings"])


# 10. Rejecting, and cancelling an approved request, both return the days.
def test_reject_and_cancel_return_days(as_):
    emp, mgr = as_("emp"), as_("mgr")
    a = apply(emp, date(2027, 4, 5), date(2027, 4, 6)).json()["request"]
    assert balance(emp)["available"] == 2
    mgr.post(f"/api/leave/requests/{a['id']}/reject", json={})
    assert balance(emp)["available"] == 4

    b = apply(emp, date(2027, 4, 5), date(2027, 4, 7)).json()["request"]
    mgr.post(f"/api/leave/requests/{b['id']}/approve", json={})
    assert balance(emp)["used"] == 3
    assert emp.post(f"/api/leave/requests/{b['id']}/cancel", json={}).status_code == 200
    bal = balance(emp)
    assert (bal["used"], bal["pending"], bal["available"]) == (0, 0, 4)


def test_status_changes_follow_the_table(as_, clock):
    emp, mgr, hr = as_("emp"), as_("mgr"), as_("hr")
    req = apply(emp, date(2027, 4, 5), date(2027, 4, 5)).json()["request"]
    emp.post(f"/api/leave/requests/{req['id']}/cancel", json={})
    r = mgr.post(f"/api/leave/requests/{req['id']}/approve", json={})
    assert r.status_code == 409
    assert r.json()["detail"] == "This request is already cancelled, so it cannot be approved."
    assert emp.post(f"/api/leave/requests/{req['id']}/cancel", json={}).status_code == 409

    started = apply(emp, date(2027, 4, 6), date(2027, 4, 6)).json()["request"]
    mgr.post(f"/api/leave/requests/{started['id']}/approve", json={})
    clock.today = date(2027, 4, 6)  # the leave has started
    r = emp.post(f"/api/leave/requests/{started['id']}/cancel", json={})
    assert r.status_code == 409 and "ask HR" in r.json()["detail"]
    assert hr.post(f"/api/leave/requests/{started['id']}/cancel", json={}).status_code == 200


# 11. Two simultaneous requests for the last day: exactly one succeeds.
def test_two_simultaneous_requests_cannot_overspend(db, org, clock):
    emp = org["emp"]
    clock.today = date(2027, 1, 4)  # exactly 1 casual day credited
    barrier = threading.Barrier(2)
    results = []

    def worker(day):
        s = session_factory()()
        try:
            me = s.get(Employee, emp.id)
            barrier.wait()
            service.apply(s, me, "CASUAL", day, day, "race", date(2027, 1, 4))
            results.append("ok")
        except AppError as e:
            results.append(e.message)
        finally:
            s.close()

    threads = [threading.Thread(target=worker, args=(d,)) for d in (date(2027, 1, 5), date(2027, 1, 6))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1, results
    assert any("have 0 available" in r for r in results if r != "ok")


# 13. A manager cannot decide another team's leave, or their own.
def test_manager_cannot_decide_other_team_or_own(as_):
    outsider_req = apply(as_("outsider"), date(2027, 4, 5), date(2027, 4, 5)).json()["request"]
    assert as_("mgr").post(f"/api/leave/requests/{outsider_req['id']}/approve", json={}).status_code == 403
    own = apply(as_("mgr"), date(2027, 4, 5), date(2027, 4, 5)).json()["request"]
    r = as_("mgr").post(f"/api/leave/requests/{own['id']}/approve", json={})
    assert r.status_code == 403
    # Their manager (HR admin) can.
    assert as_("hr").post(f"/api/leave/requests/{own['id']}/approve", json={}).status_code == 200


def test_hr_admin_cannot_approve_own_leave_but_another_hr_can(as_):
    own = apply(as_("hr2"), date(2027, 4, 5), date(2027, 4, 5)).json()["request"]
    assert as_("hr2").post(f"/api/leave/requests/{own['id']}/approve", json={}).status_code == 403
    assert as_("hr").post(f"/api/leave/requests/{own['id']}/approve", json={}).status_code == 200


def test_employee_cannot_see_others_leave(as_):
    req = apply(as_("emp2"), date(2027, 4, 5), date(2027, 4, 5)).json()["request"]
    assert as_("emp").get(f"/api/leave/requests/{req['id']}").status_code == 403
    assert as_("emp").get(f"/api/leave/requests/999999").status_code == 403
    assert as_("emp").get("/api/leave/requests", params={"scope": "team"}).status_code == 403
    team = as_("mgr").get("/api/leave/requests", params={"scope": "team"}).json()
    assert [r["id"] for r in team] == [req["id"]]
    assert as_("other_mgr").get("/api/leave/requests", params={"scope": "team"}).json() == []
