"""Read employee and holiday spreadsheets (.xlsx or .csv) into validated rows.

Column names are matched loosely ("Emp ID", "Employee Code" and "Code" all
work) so a differently laid-out file can still be loaded. Every problem is
reported with its spreadsheet row number; nothing is saved by this module.
"""

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from openpyxl import load_workbook

from app.models import Role

MAX_ROWS = 2000


class SheetError(Exception):
    """The file as a whole cannot be read (wrong type, no header row...)."""


def _key(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


EMPLOYEE_COLUMNS = {
    "code": ["employeecode", "empcode", "employeeid", "empid", "code", "staffid", "employeeno", "employeenumber", "id"],
    "name": ["fullname", "name", "employeename", "empname"],
    "first_name": ["firstname", "givenname"],
    "last_name": ["lastname", "surname", "familyname"],
    "email": ["email", "emailid", "emailaddress", "workemail", "officialemail", "officeemail", "mail"],
    "role": ["role", "accessrole", "portalrole", "systemrole", "userrole", "accesslevel"],
    "department": ["department", "dept", "team", "function"],
    "designation": ["designation", "title", "jobtitle", "position"],
    "manager": ["managercode", "managerid", "manageremployeecode", "reportingmanager", "reportingmanagercode",
                "reportingmanagerid", "reportingmanageremail", "manager", "manageremail", "reportsto",
                "linemanager", "managername"],
    "joined_on": ["dateofjoining", "joiningdate", "doj", "joinedon", "joindate", "startdate", "datejoined",
                  "hiredate", "dateofhire"],
    "phone": ["phone", "mobile", "phonenumber", "mobilenumber", "contactnumber", "contact"],
    "status": ["status", "active", "isactive", "employmentstatus", "employeestatus"],
    "address": ["address", "residentialaddress", "currentaddress"],
    "emergency_contact": ["emergencycontact", "emergencycontactnumber", "emergencyphone"],
}

HOLIDAY_COLUMNS = {
    "date": ["date", "holidaydate", "day", "on"],
    "name": ["holiday", "name", "holidayname", "occasion", "description", "festival", "event", "title"],
}

ROLE_VALUES = {
    Role.HR_ADMIN: {"hradmin", "hr", "admin", "administrator", "hradministrator", "hradmins"},
    Role.MANAGER: {"manager", "teamlead", "lead", "mgr", "teammanager", "reportingmanager"},
    Role.EMPLOYEE: {"employee", "staff", "member", "emp", "user", "associate"},
}
ACTIVE_VALUES = {"", "active", "yes", "y", "true", "1", "current", "working", "employed"}
INACTIVE_VALUES = {"inactive", "no", "n", "false", "0", "left", "exited", "resigned", "terminated",
                   "deactivated", "former", "relieved"}

DATE_FORMATS = ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y/%m/%d", "%d %b %Y", "%d-%b-%Y",
                "%d %B %Y", "%d-%B-%Y", "%b %d, %Y", "%B %d, %Y", "%d %b, %Y", "%Y-%m-%d %H:%M:%S"]


def parse_date(value) -> tuple[date | None, str | None, str | None]:
    """Returns (date, error, warning). Text dates are read day-first (Indian style)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, "is empty", None
    if isinstance(value, datetime):
        return value.date(), None, None
    if isinstance(value, date):
        return value, None, None
    if isinstance(value, (int, float)) and 20000 <= value <= 80000:  # Excel serial day number
        return date(1899, 12, 30) + timedelta(days=int(value)), None, None
    text = str(value).strip()
    for f in DATE_FORMATS:
        try:
            d = datetime.strptime(text, f).date()
        except ValueError:
            continue
        warning = None
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.]\d{4}", text)
        if m and int(m.group(1)) <= 12 and int(m.group(2)) <= 12 and m.group(1) != m.group(2):
            warning = f"'{text}' was read as day-month-year ({d.strftime('%d %b %Y')})"
        return d, None, warning
    return None, f"'{text}' is not a date (use YYYY-MM-DD or DD-MM-YYYY)", None


def _cell_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def read_table(content: bytes, filename: str) -> list[tuple[str, list[list]]]:
    """Returns [(sheet_name, rows)] with raw cell values."""
    name = (filename or "").lower()
    if name.endswith(".csv"):
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("latin-1")
        return [("CSV", [list(r) for r in csv.reader(io.StringIO(text))])]
    if name.endswith(".xls"):
        raise SheetError("Old .xls files are not supported. Open the file in Excel and save it as .xlsx.")
    if not (name.endswith(".xlsx") or name.endswith(".xlsm")):
        raise SheetError("Upload an Excel .xlsx file (or a .csv file).")
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as e:
        raise SheetError(f"This file could not be opened as an Excel workbook ({type(e).__name__}).") from None
    out = []
    for ws in wb.worksheets:
        rows = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i > MAX_ROWS + 20:
                raise SheetError(f"The sheet '{ws.title}' has more than {MAX_ROWS} rows.")
            rows.append(list(row))
        out.append((ws.title, rows))
    wb.close()
    return out


def _find_header(rows: list[list], columns: dict[str, list[str]], required: set[str]):
    """Find the first row (within the top 15) whose cells name all required columns."""
    for idx, row in enumerate(rows[:15]):
        keys = [_key(c) for c in row]
        mapping: dict[str, int] = {}
        for field_name, aliases in columns.items():
            for alias in aliases:  # aliases are in priority order
                if alias in keys:
                    col = keys.index(alias)
                    if col not in mapping.values():
                        mapping[field_name] = col
                        break
        have = set(mapping)
        if "first_name" in have:  # First Name + Last Name columns stand in for Full Name
            have.add("name")
        if required <= have:
            return idx, mapping
    return None, None


@dataclass
class RowIssue:
    row: int
    message: str


@dataclass
class EmployeeRow:
    row: int
    code: str
    name: str
    email: str
    role: str | None  # None = not given; derived later
    department: str
    designation: str
    manager_ref: str
    joined_on: date
    phone: str
    is_active: bool
    address: str | None = None
    emergency_contact: str | None = None


@dataclass
class ParsedSheet:
    sheet: str
    rows: list = field(default_factory=list)
    errors: list[RowIssue] = field(default_factory=list)
    warnings: list[RowIssue] = field(default_factory=list)
    columns: dict[str, str] = field(default_factory=dict)
    role_column: bool = True


def parse_employees(content: bytes, filename: str) -> ParsedSheet:
    tables = read_table(content, filename)
    for sheet_name, rows in tables:
        header_idx, mapping = _find_header(rows, EMPLOYEE_COLUMNS, {"name", "email", "joined_on"})
        if header_idx is not None:
            break
    else:
        raise SheetError(
            "No header row found. The sheet needs at least these columns: Full Name (or First/Last Name), "
            "Email and Date of Joining. Optional: Employee Code, Role, Department, Designation, "
            "Manager Code, Phone, Status.")

    header = rows[header_idx]
    result = ParsedSheet(sheet=sheet_name, columns={f: str(header[i]) for f, i in mapping.items()},
                         role_column="role" in mapping)

    def get(raw, f):
        i = mapping.get(f)
        return raw[i] if i is not None and i < len(raw) else None

    for offset, raw in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        if all(_cell_text(c) == "" for c in raw):
            continue
        if len(result.rows) + len(result.errors) >= MAX_ROWS:
            raise SheetError(f"The file has more than {MAX_ROWS} people.")
        errs = []
        name = _cell_text(get(raw, "name"))
        if not name and ("first_name" in mapping or "last_name" in mapping):
            name = " ".join(p for p in (_cell_text(get(raw, "first_name")), _cell_text(get(raw, "last_name"))) if p)
        if not name:
            errs.append("name is empty")
        elif len(name) > 120:
            errs.append("name is longer than 120 characters")
        email = _cell_text(get(raw, "email")).lower()
        if not email:
            errs.append("email is empty")
        elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            errs.append(f"'{email}' is not a valid email")
        code = _cell_text(get(raw, "code")).upper()
        if len(code) > 20:
            errs.append("employee code is longer than 20 characters")

        role = None
        if "role" in mapping:
            role_raw = _key(get(raw, "role"))
            role = next((r.value for r, vals in ROLE_VALUES.items() if role_raw in vals), None)
            if role is None:
                errs.append(f"role '{_cell_text(get(raw, 'role'))}' is not HR Admin, Manager or Employee")

        joined, date_err, date_warn = parse_date(get(raw, "joined_on"))
        if date_err:
            errs.append(f"date of joining {date_err}")
        elif joined and not (date(1950, 1, 1) <= joined <= date(2100, 12, 31)):
            errs.append(f"date of joining {joined.isoformat()} is out of range")
        if date_warn:
            result.warnings.append(RowIssue(offset, date_warn))

        status_raw = _key(get(raw, "status")) if "status" in mapping else ""
        if isinstance(get(raw, "status"), bool):
            status_raw = "true" if get(raw, "status") else "false"
        if status_raw in ACTIVE_VALUES:
            active = True
        elif status_raw in INACTIVE_VALUES:
            active = False
        else:
            errs.append(f"status '{_cell_text(get(raw, 'status'))}' should be Active or Inactive")
            active = True

        phone = _cell_text(get(raw, "phone"))[:30]
        if errs:
            result.errors.append(RowIssue(offset, "; ".join(errs)))
            continue
        result.rows.append(EmployeeRow(
            row=offset, code=code, name=name, email=email, role=role,
            department=_cell_text(get(raw, "department"))[:80],
            designation=_cell_text(get(raw, "designation"))[:120],
            manager_ref=_cell_text(get(raw, "manager")), joined_on=joined, phone=phone, is_active=active,
            address=_cell_text(get(raw, "address"))[:300] if "address" in mapping else None,
            emergency_contact=_cell_text(get(raw, "emergency_contact"))[:200] if "emergency_contact" in mapping else None,
        ))
    if not result.rows and not result.errors:
        raise SheetError("The sheet has a header row but no people in it.")
    return result


@dataclass
class HolidayRow:
    row: int
    date: date
    name: str


def parse_holidays(content: bytes, filename: str) -> ParsedSheet:
    tables = read_table(content, filename)
    for sheet_name, rows in tables:
        header_idx, mapping = _find_header(rows, HOLIDAY_COLUMNS, {"date", "name"})
        if header_idx is not None:
            break
    else:
        raise SheetError("No header row found. The holiday sheet needs a Date column and a Holiday (name) column.")
    header = rows[header_idx]
    result = ParsedSheet(sheet=sheet_name, columns={f: str(header[i]) for f, i in mapping.items()})
    seen: dict[date, int] = {}
    for offset, raw in enumerate(rows[header_idx + 1:], start=header_idx + 2):
        if all(_cell_text(c) == "" for c in raw):
            continue
        d_raw = raw[mapping["date"]] if mapping["date"] < len(raw) else None
        name = _cell_text(raw[mapping["name"]] if mapping["name"] < len(raw) else None)[:120]
        d, err, warn = parse_date(d_raw)
        errs = []
        if err:
            errs.append(f"date {err}")
        if not name:
            errs.append("holiday name is empty")
        if d and d in seen:
            errs.append(f"{d.isoformat()} is listed twice (also row {seen[d]})")
        if warn:
            result.warnings.append(RowIssue(offset, warn))
        if errs:
            result.errors.append(RowIssue(offset, "; ".join(errs)))
            continue
        seen[d] = offset
        if d.weekday() >= 5:
            result.warnings.append(RowIssue(offset, f"{name} ({d.isoformat()}) falls on a {d.strftime('%A')}; "
                                                    "it does not change any leave count"))
        result.rows.append(HolidayRow(row=offset, date=d, name=name))
    if not result.rows and not result.errors:
        raise SheetError("The sheet has a header row but no holidays in it.")
    return result
