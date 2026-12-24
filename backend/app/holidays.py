from datetime import date

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import extract, select
from sqlalchemy.orm import Session

from app import audit, permissions
from app.deps import DB, CurrentUser
from app.errors import Conflict, Forbidden
from app.models import Holiday

router = APIRouter(prefix="/api/holidays", tags=["holidays"])


def holiday_map(db: Session, start: date, end: date) -> dict[date, str]:
    rows = db.execute(select(Holiday.date, Holiday.name).where(Holiday.date.between(start, end))).all()
    return {d: n for d, n in rows}


def years_with_holidays(db: Session) -> set[int]:
    return {int(y) for y in db.scalars(select(extract("year", Holiday.date)).distinct()).all()}


class HolidayOut(BaseModel):
    id: int
    date: date
    name: str
    weekday: str


class HolidayIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: date
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


def out(h: Holiday) -> HolidayOut:
    return HolidayOut(id=h.id, date=h.date, name=h.name, weekday=h.date.strftime("%A"))


@router.get("", response_model=dict)
def list_holidays(user: CurrentUser, db: DB, year: int | None = Query(default=None, ge=2000, le=2100)):
    stmt = select(Holiday).order_by(Holiday.date)
    if year:
        stmt = stmt.where(extract("year", Holiday.date) == year)
    return {
        "holidays": [out(h).model_dump(mode="json") for h in db.scalars(stmt).all()],
        "years_loaded": sorted(years_with_holidays(db)),
    }


@router.post("", response_model=HolidayOut, status_code=201)
def add_holiday(body: HolidayIn, user: CurrentUser, db: DB):
    permissions.require_hr(user)
    if db.scalar(select(Holiday).where(Holiday.date == body.date)):
        raise Conflict(f"{body.date.isoformat()} is already a holiday.", field="date")
    h = Holiday(date=body.date, name=body.name)
    db.add(h)
    db.flush()
    audit.record(db, user.id, "holiday.add", "holiday", h.id, None, {"date": h.date.isoformat(), "name": h.name})
    db.commit()
    return out(h)


@router.delete("/{holiday_id}", status_code=204)
def delete_holiday(holiday_id: int, user: CurrentUser, db: DB):
    permissions.require_hr(user)
    h = db.get(Holiday, holiday_id)
    if h is None:
        raise Forbidden()
    audit.record(db, user.id, "holiday.delete", "holiday", h.id, {"date": h.date.isoformat(), "name": h.name}, None)
    db.delete(h)
    db.commit()
