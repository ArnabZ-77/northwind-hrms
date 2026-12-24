export type Role = 'HR_ADMIN' | 'MANAGER' | 'EMPLOYEE'
export type LeaveType = 'CASUAL' | 'SICK'
export type LeaveStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'CANCELLED'
export type AttendanceStatus = 'PRESENT' | 'ABSENT' | 'HALF_DAY'

export interface Me {
  id: number
  code: string
  name: string
  email: string
  role: Role
  department: string
  designation: string
  joined_on: string
  manager: { id: number; name: string } | null
  direct_report_count: number
  today: string
  ai_enabled: boolean
  ai_model: string | null
}

export interface EmployeeRef {
  id: number
  code: string
  name: string
}

export interface EmployeeListItem {
  id: number
  code: string
  name: string
  email: string
  role: Role
  department: string
  designation: string
  joined_on: string
  is_active: boolean
  manager: EmployeeRef | null
  direct_report_count: number
}

export interface EmployeeDetail extends Omit<EmployeeListItem, 'direct_report_count'> {
  access: 'full' | 'basic'
  phone: string | null
  address: string | null
  emergency_contact: string | null
  direct_reports: EmployeeRef[]
  created_at: string | null
}

export interface Balance {
  type: LeaveType
  year: number
  credited: number
  used: number
  pending: number
  available: number
}

export interface BalanceResponse {
  employee: EmployeeRef
  joined_on: string
  year: number
  today: string
  balances: Balance[]
  note: string
}

export interface LeaveRequest {
  id: number
  employee: EmployeeRef
  type: LeaveType
  start_date: string
  end_date: string
  days: number
  status: LeaveStatus
  reason: string
  created_at: string
  decided_by: EmployeeRef | null
  decided_at: string | null
  decision_note: string
  cancelled_by: EmployeeRef | null
  cancelled_at: string | null
  charged_dates: string[]
  can_decide: boolean
  can_cancel: boolean
}

export interface LeavePreview {
  type: LeaveType
  start_date: string
  end_date: string
  calendar_days: number
  charged_dates: string[]
  excluded: { date: string; reason: string }[]
  by_year: (Balance & { needed: number })[]
  warnings: string[]
  summary: string
  ok: boolean
  error: string | null
  error_kind: 'invalid' | 'overlap' | 'balance' | null
}

export interface Holiday {
  id: number
  date: string
  name: string
  weekday: string
}

export type DayKind =
  | 'PRESENT'
  | 'ABSENT'
  | 'HALF_DAY'
  | 'LEAVE'
  | 'HOLIDAY'
  | 'WEEKEND'
  | 'NOT_MARKED'
  | 'FUTURE'
  | 'BEFORE_JOINING'

export interface MonthDay {
  date: string
  weekday: string
  kind: DayKind
  label: string | null
  pending_leave: boolean
  can_mark: boolean
}

export interface MonthView {
  employee: { id: number; code: string; name: string; joined_on: string; is_active: boolean }
  month: string
  today: string
  days: MonthDay[]
  summary: Record<string, number>
  prev_month: string
  next_month: string
}

export interface RosterRow {
  employee: { id: number; code: string; name: string; department: string }
  kind: DayKind
  label: string | null
  pending_leave: boolean
  can_mark: boolean
}

export interface Roster {
  date: string
  today: string
  weekday: string
  is_weekend: boolean
  holiday: string | null
  rows: RosterRow[]
}

export interface Dashboard {
  scope: 'company' | 'team' | 'self'
  today: string
  headcount: {
    active: number
    inactive: number
    by_department: Record<string, number>
    by_role: Record<Role, number>
  }
  attendance_today: {
    expected: number
    present: number
    half_day: number
    absent: number
    on_leave: number
    not_marked: number
    non_working_reason: string | null
  }
  pending_approvals: {
    count: number
    items: { id: number; employee: { id: number; name: string }; type: LeaveType; start_date: string; end_date: string; days: number }[]
  }
  my_balance: Balance[]
  recent_joiners: { id: number; name: string; joined_on: string; department: string }[]
}

export interface PolicyAnswer {
  answerable: boolean
  answer: string
  section: { id: string; title: string } | null
  quotes: { line: number; page: number; text: string }[]
  personal_hint: boolean
  reason: string | null
  question: string
  document: { id: number; title: string }
  cached: boolean
  model: string
  latency_ms: number
}

export interface PolicyDocument {
  id: number
  title: string
  filename: string
  pages: number
  sections: { id: string; title: string; lines: { line: number; page: number; text: string }[] }[]
}

export interface ScreeningCell {
  requirement_id: number
  status: 'supported' | 'not_shown'
  quotes: { line: number; text: string }[]
  reason: string
  overridden: boolean
}

export interface ScreeningGrid {
  job_description: { id: number; title: string; filename: string }
  requirements: { id: number; position: number; text: string; source: string }[]
  candidates: {
    id: number
    title: string
    filename: string
    status: 'done' | 'not_run'
    cells: ScreeningCell[]
    supported_count: number | null
    screened_at?: string
    model?: string
  }[]
  ai_enabled: boolean
  model: string | null
}

export interface ImportIssue {
  row: number | null
  message: string
}

export interface EmployeeImportPlan {
  mode: 'merge' | 'replace'
  sheet: string
  columns: Record<string, string>
  rows_read: number
  creates: Record<string, string | boolean | null>[]
  updates: { row: number; code: string; name: string; changes: Record<string, [unknown, unknown]> }[]
  unchanged: number
  deactivations: { code: string; name: string; reason: string }[]
  reactivations: { code: string; name: string }[]
  errors: ImportIssue[]
  warnings: ImportIssue[]
  can_apply: boolean
}

export interface HolidayImportPlan {
  sheet: string
  columns: Record<string, string>
  years: number[]
  rows_read: number
  added: { date: string; name: string }[]
  removed: { date: string; name: string }[]
  renamed: { date: string; old: string; name: string }[]
  unchanged: number
  errors: ImportIssue[]
  warnings: ImportIssue[]
  can_apply: boolean
}

export interface DocumentInfo {
  id: number
  kind: 'POLICY' | 'JD' | 'RESUME'
  title: string
  filename: string
  pages: number
  lines: number
  created_at: string
}

export interface AuditEntry {
  id: number
  actor: string | null
  action: string
  entity: string
  entity_id: number | null
  before: Record<string, unknown> | null
  after: Record<string, unknown> | null
  created_at: string
}
