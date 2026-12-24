"""Request dependencies shared by every router."""

from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clock import get_today
from app.db import get_db
from app.errors import Unauthorized
from app.models import Employee, SessionToken
from app.security import COOKIE_NAME, hash_token

DB = Annotated[Session, Depends(get_db)]
Today = Annotated[date, Depends(get_today)]


def current_user(request: Request, db: DB) -> Employee:
    """Runs on every authenticated request: valid, unexpired session AND an active account.

    Checking is_active here (not only at login) means deactivation ends access
    immediately even if a session row were somehow left behind.
    """
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise Unauthorized("Please log in.")
    row = db.execute(
        select(SessionToken, Employee)
        .join(Employee, Employee.id == SessionToken.employee_id)
        .where(SessionToken.token_hash == hash_token(token))
    ).first()
    if row is None:
        raise Unauthorized("Your session has ended. Please log in again.")
    session, employee = row
    if session.expires_at <= datetime.now(timezone.utc):
        db.delete(session)
        db.commit()
        raise Unauthorized("Your session has expired. Please log in again.")
    if not employee.is_active:
        raise Unauthorized("This account has been deactivated.")
    request.state.session_id = session.id
    return employee


CurrentUser = Annotated[Employee, Depends(current_user)]
