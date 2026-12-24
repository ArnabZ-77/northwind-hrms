from datetime import date, datetime, timezone

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select

from app import ratelimit
from app.ai import llm
from app.deps import DB, CurrentUser, Today
from app.errors import BadRequest, Forbidden, Unauthorized
from app.models import Employee, SessionToken
from app.security import (
    COOKIE_NAME,
    create_session,
    hash_password,
    hash_token,
    verify_password,
)
from app.config import get_settings

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class PasswordChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class ManagerRef(BaseModel):
    id: int
    name: str


class MeOut(BaseModel):
    id: int
    code: str
    name: str
    email: str
    role: str
    department: str
    designation: str
    joined_on: date
    manager: ManagerRef | None
    direct_report_count: int
    today: date
    ai_enabled: bool
    ai_model: str | None


def me_out(db, user: Employee, today: date) -> MeOut:
    reports = db.scalar(
        select(func.count()).select_from(Employee).where(Employee.manager_id == user.id, Employee.is_active)
    )
    return MeOut(
        id=user.id, code=user.code, name=user.name, email=user.email, role=user.role,
        department=user.department, designation=user.designation, joined_on=user.joined_on,
        manager=ManagerRef(id=user.manager.id, name=user.manager.name) if user.manager else None,
        direct_report_count=reports or 0, today=today,
        ai_enabled=llm.is_enabled(), ai_model=llm.model_name() if llm.is_enabled() else None,
    )


@router.post("/login", response_model=MeOut)
def login(body: LoginIn, request: Request, response: Response, db: DB, today: Today):
    email = body.email.strip().lower()
    ip = request.client.host if request.client else "unknown"
    busy = "Too many failed login attempts."
    ratelimit.login_failures_by_email.check(email, busy)
    ratelimit.login_failures_by_ip.check(ip, busy)
    user = db.scalar(select(Employee).where(Employee.email == email))
    # verify_password runs even for unknown emails so timing does not reveal which emails exist.
    if not verify_password(body.password, user.password_hash if user else None) or user is None:
        ratelimit.login_failures_by_email.hit(email)
        ratelimit.login_failures_by_ip.hit(ip)
        raise Unauthorized("Email or password is incorrect.")
    ratelimit.login_failures_by_email.reset(email)
    if not user.is_active:
        raise Forbidden("This account has been deactivated. Contact HR if you think this is a mistake.")
    db.execute(delete(SessionToken).where(
        SessionToken.employee_id == user.id, SessionToken.expires_at <= datetime.now(timezone.utc)))
    token, expires = create_session(db, user.id)
    db.commit()
    settings = get_settings()
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, samesite="lax", secure=settings.cookie_secure,
        max_age=settings.session_hours * 3600, path="/",
    )
    return me_out(db, user, today)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: DB):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.execute(delete(SessionToken).where(SessionToken.token_hash == hash_token(token)))
        db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")
    response.status_code = 204
    return response


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser, db: DB, today: Today):
    return me_out(db, user, today)


@router.post("/password", status_code=204)
def change_password(body: PasswordChangeIn, request: Request, user: CurrentUser, db: DB):
    if not verify_password(body.current_password, user.password_hash):
        raise BadRequest("Your current password is incorrect.", field="current_password")
    if body.current_password == body.new_password:
        raise BadRequest("The new password must be different from the current one.", field="new_password")
    user.password_hash = hash_password(body.new_password)
    # Keep this session, end every other one.
    db.execute(delete(SessionToken).where(
        SessionToken.employee_id == user.id, SessionToken.id != request.state.session_id))
    db.commit()
    return Response(status_code=204)
