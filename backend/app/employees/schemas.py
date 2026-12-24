from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import Role

PHONE_CHARS = set("0123456789+-() ")


def _clean(v):
    return v.strip() if isinstance(v, str) else v


def _phone(v: str) -> str:
    v = v.strip()
    if v and (not set(v) <= PHONE_CHARS or sum(c.isdigit() for c in v) < 6):
        raise ValueError("Use digits, spaces and + - ( ) only, with at least 6 digits")
    return v


class EmployeeRef(BaseModel):
    id: int
    code: str
    name: str


class EmployeeBasic(BaseModel):
    """What a manager may see about a direct report."""

    id: int
    code: str
    name: str
    email: str
    role: str
    department: str
    designation: str
    joined_on: date
    is_active: bool
    manager: EmployeeRef | None


class EmployeeListItem(EmployeeBasic):
    direct_report_count: int


class EmployeeDetail(EmployeeBasic):
    access: str  # "full" or "basic"
    phone: str | None = None
    address: str | None = None
    emergency_contact: str | None = None
    direct_reports: list[EmployeeRef] = []
    created_at: datetime | None = None


class SelfUpdate(BaseModel):
    """The only fields a person may change on their own record. Anything else
    (role, manager, email...) is rejected with 422 rather than silently ignored."""

    model_config = ConfigDict(extra="forbid")
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=300)
    emergency_contact: str | None = Field(default=None, max_length=200)

    _strip = field_validator("address", "emergency_contact", mode="before")(_clean)

    @field_validator("phone")
    @classmethod
    def _check_phone(cls, v):
        return None if v is None else _phone(v)


class AdminUpdate(SelfUpdate):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=254)
    role: Role | None = None
    department: str | None = Field(default=None, max_length=80)
    designation: str | None = Field(default=None, max_length=120)
    manager_id: int | None = None
    joined_on: date | None = None

    _strip2 = field_validator("name", "email", "department", "designation", mode="before")(_clean)


class EmployeeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str | None = Field(default=None, max_length=20)
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(max_length=254)
    role: Role = Role.EMPLOYEE
    department: str = Field(default="", max_length=80)
    designation: str = Field(default="", max_length=120)
    manager_id: int | None = None
    joined_on: date
    phone: str = Field(default="", max_length=30)
    address: str = Field(default="", max_length=300)
    emergency_contact: str = Field(default="", max_length=200)
    password: str = Field(min_length=8, max_length=200)

    _strip = field_validator("code", "name", "email", "department", "designation", "address",
                             "emergency_contact", mode="before")(_clean)

    @field_validator("phone")
    @classmethod
    def _check_phone(cls, v):
        return _phone(v)


class PasswordResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_password: str = Field(min_length=8, max_length=200)


class ActionResult(BaseModel):
    employee: EmployeeDetail
    warnings: list[str] = []
