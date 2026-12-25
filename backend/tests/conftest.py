"""Tests run against a real PostgreSQL database (the overlap guard and row locks
cannot be tested on SQLite). Set TEST_DATABASE_URL; the database is wiped."""

from datetime import date

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import text

from app import ratelimit
from app.clock import get_today
from app.config import BACKEND_DIR, REPO_DIR, normalize_db_url
from app.db import session_factory, set_engine
from app.main import app
from app.models import Employee, Holiday, Role
from app.security import COOKIE_NAME, create_session, hash_password


class TestSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"), extra="ignore")
    test_database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/northwind_test"


TABLES = ["sessions", "leave_days", "leave_requests", "attendance", "audit_log", "ai_runs",
          "screening_requirements", "documents", "holidays", "employees"]
PASSWORD = "correct-horse-9"
_HASH = hash_password(PASSWORD)  # computed once; Argon2 is deliberately slow

HOLIDAYS_2027 = {
    date(2027, 1, 1): "New Year's Day", date(2027, 1, 26): "Republic Day", date(2027, 3, 10): "Id-ul-Fitr",
    date(2027, 3, 22): "Holi", date(2027, 3, 26): "Good Friday", date(2027, 5, 1): "Labour Day",
    date(2027, 8, 15): "Independence Day", date(2027, 10, 2): "Gandhi Jayanti", date(2027, 10, 29): "Diwali",
    date(2027, 12, 25): "Christmas Day",
}


@pytest.fixture(scope="session")
def engine():
    url = normalize_db_url(TestSettings().test_database_url)
    eng = set_engine(url)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["database_url"] = url
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture(autouse=True)
def no_real_ai(monkeypatch):
    """Tests never reach the real Gemini API, even when .env holds a real key."""
    from app.ai import llm
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "gemini_api_key", "")
    monkeypatch.setattr(get_settings(), "gemini_base_url", "")
    monkeypatch.setattr(get_settings(), "xai_api_key", "")
    monkeypatch.setattr(llm, "_client", None)
    llm.reset_cooldowns()


@pytest.fixture(autouse=True)
def clean(engine):
    ratelimit.reset_all()
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def db(engine):
    s = session_factory()()
    yield s
    s.close()


class Clock:
    def __init__(self):
        self.today = date(2027, 4, 1)


@pytest.fixture
def clock():
    c = Clock()
    app.dependency_overrides[get_today] = lambda: c.today
    yield c
    app.dependency_overrides.pop(get_today, None)


@pytest.fixture
def holidays(db):
    for d, n in HOLIDAYS_2027.items():
        db.add(Holiday(date=d, name=n))
    db.commit()
    return HOLIDAYS_2027


def make_employee(db, name: str, role: str = Role.EMPLOYEE, manager: Employee | None = None,
                  joined: date = date(2020, 1, 6), active: bool = True, code: str | None = None) -> Employee:
    n = db.query(Employee).count() + 1
    e = Employee(code=code or f"T{n:03d}", name=name, email=f"{name.lower().replace(' ', '.')}@test.example",
                 role=role, manager_id=manager.id if manager else None, joined_on=joined, is_active=active,
                 password_hash=_HASH, department="Engineering", designation="Tester")
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


@pytest.fixture
def org(db, clock, holidays):
    """HR admin -> two managers -> employees, all long-serving."""
    hr = make_employee(db, "Hana Hr", Role.HR_ADMIN)
    hr2 = make_employee(db, "Harry Hr", Role.HR_ADMIN, manager=hr)
    mgr = make_employee(db, "Mona Manager", Role.MANAGER, manager=hr)
    other_mgr = make_employee(db, "Otto Manager", Role.MANAGER, manager=hr)
    emp = make_employee(db, "Eve Employee", manager=mgr)
    emp2 = make_employee(db, "Eli Employee", manager=mgr)
    outsider = make_employee(db, "Olga Outsider", manager=other_mgr)
    return {"hr": hr, "hr2": hr2, "mgr": mgr, "other_mgr": other_mgr, "emp": emp, "emp2": emp2,
            "outsider": outsider}


def login_as(db, employee: Employee) -> TestClient:
    token, _ = create_session(db, employee.id)
    db.commit()
    client = TestClient(app)
    client.cookies.set(COOKIE_NAME, token)
    return client


@pytest.fixture
def as_(db, org):
    clients = {}

    def get(key: str) -> TestClient:
        if key not in clients:
            clients[key] = login_as(db, org[key])
        return clients[key]

    return get
