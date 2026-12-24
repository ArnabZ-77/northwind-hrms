import type { LeaveStatus, LeaveType, Role } from '@/api/types'

// Dates arrive as YYYY-MM-DD strings (business dates in India). Parse them as
// local calendar dates, never through UTC, so a date never shifts by a day.
export function parseDate(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return new Date(y, m - 1, d)
}

export function isoDate(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

const dayFmt = new Intl.DateTimeFormat('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
const shortFmt = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short' })
const longFmt = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
const monthFmt = new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric' })
const stampFmt = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

export const fmtDay = (iso: string) => dayFmt.format(parseDate(iso))
export const fmtShort = (iso: string) => shortFmt.format(parseDate(iso))
export const fmtDate = (iso: string) => longFmt.format(parseDate(iso))
export const fmtMonth = (yyyyMm: string) => monthFmt.format(parseDate(`${yyyyMm}-01`))
export const fmtStamp = (iso: string) => stampFmt.format(new Date(iso))

export function fmtRange(start: string, end: string) {
  if (start === end) return fmtDate(start)
  const s = parseDate(start)
  const e = parseDate(end)
  if (s.getFullYear() === e.getFullYear()) return `${fmtShort(start)} – ${fmtDate(end)}`
  return `${fmtDate(start)} – ${fmtDate(end)}`
}

export const ROLE_LABEL: Record<Role, string> = { HR_ADMIN: 'HR admin', MANAGER: 'Manager', EMPLOYEE: 'Employee' }
export const LEAVE_LABEL: Record<LeaveType, string> = { CASUAL: 'Casual', SICK: 'Sick' }
export const STATUS_LABEL: Record<LeaveStatus, string> = {
  PENDING: 'Pending',
  APPROVED: 'Approved',
  REJECTED: 'Rejected',
  CANCELLED: 'Cancelled',
}

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

export function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join('')
}
