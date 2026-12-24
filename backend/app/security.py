"""Passwords (Argon2 via pwdlib) and session tokens.

A session is a random token in an HttpOnly cookie. Only its SHA-256 hash is
stored, so a database leak does not hand out live sessions, and there is no
signing secret to leak. Deleting a person's rows ends their access at once.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from pwdlib import PasswordHash
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import SessionToken

COOKIE_NAME = "nw_session"
_hasher = PasswordHash.recommended()
# Verified against when the email is unknown, so a wrong email and a wrong
# password take the same time.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password, password_hash or _DUMMY_HASH)
    except Exception:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, employee_id: int) -> tuple[str, datetime]:
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(hours=get_settings().session_hours)
    db.add(SessionToken(token_hash=hash_token(token), employee_id=employee_id, expires_at=expires))
    return token, expires


def end_all_sessions(db: Session, employee_id: int) -> None:
    db.execute(delete(SessionToken).where(SessionToken.employee_id == employee_id))
