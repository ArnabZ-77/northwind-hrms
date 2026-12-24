import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { api, get, post, qs } from '@/api/client'
import type { AttendanceStatus, DayKind, EmployeeListItem, MonthDay, MonthView, Roster } from '@/api/types'
import { EmptyState, ErrorState, Loading, PageHeader, Panel } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { canApprove, isHR, useMe } from '@/lib/auth'
import { fmtDay, fmtMonth, parseDate } from '@/lib/format'
import { cn } from '@/lib/utils'

const KIND: Record<DayKind, { label: string; cls: string }> = {
  PRESENT: { label: 'Present', cls: 'bg-present-soft text-present border-present/30' },
  HALF_DAY: { label: 'Half day', cls: 'bg-halfday-soft text-halfday border-halfday/30' },
  ABSENT: { label: 'Absent', cls: 'bg-absent-soft text-absent border-absent/30' },
  LEAVE: { label: 'On leave', cls: 'bg-leave-soft text-leave border-leave/30' },
  HOLIDAY: { label: 'Holiday', cls: 'bg-holiday-soft text-holiday border-holiday/30' },
  WEEKEND: { label: 'Weekend', cls: 'hatch bg-weekend text-muted-foreground border-transparent' },
  NOT_MARKED: { label: 'Not marked', cls: 'bg-card text-muted-foreground border-dashed border-input' },
  FUTURE: { label: '', cls: 'bg-card/60 text-muted-foreground/60 border-transparent' },
  BEFORE_JOINING: { label: 'Before joining', cls: 'bg-transparent text-muted-foreground/50 border-transparent' },
}
const MARKS: { value: AttendanceStatus; label: string }[] = [
  { value: 'PRESENT', label: 'Present' },
  { value: 'HALF_DAY', label: 'Half day' },
  { value: 'ABSENT', label: 'Absent' },
]

function useMark() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { employee_id?: number; date?: string; status: AttendanceStatus }) => post('/api/attendance', body),
    onSuccess: () => {
      toast.success('Attendance saved')
      qc.invalidateQueries({ queryKey: ['attendance'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (e) => toast.error(e.message),
  })
}

export function AttendancePage() {
  const { data: me } = useMe()
  const [employeeId, setEmployeeId] = useState<number | null>(null)
  const viewing = employeeId ?? me?.id
  return (
    <>
      <PageHeader
        title="Attendance"
        description="Mark yourself present, absent or half day for today. Weekends, holidays and approved leave appear in the calendar but are never stored as attendance, and a half day does not use leave."
      />
      <div className="space-y-5">
        <TodayPanel />
        <MonthPanel employeeId={viewing!} onEmployeeChange={setEmployeeId} />
        {canApprove(me) && <RosterPanel />}
      </div>
    </>
  )
}

function TodayPanel() {
  const { data: me } = useMe()
  const month = me?.today.slice(0, 7)
  const q = useQuery({
    queryKey: ['attendance', 'month', me?.id, month],
    queryFn: () => get<MonthView>(`/api/attendance/month${qs({ month })}`),
    enabled: Boolean(month),
  })
  const mark = useMark()
  if (!me) return null
  const today = q.data?.days.find((d) => d.date === me.today)
  return (
    <Panel title={`Today, ${fmtDay(me.today)}`}>
      {q.isLoading ? <Loading rows={1} /> : q.error ? <ErrorState error={q.error} /> : !today ? null : today.can_mark ? (
        <div className="flex flex-wrap items-center gap-3">
          <p className="text-sm text-muted-foreground">
            {today.kind === 'NOT_MARKED' ? 'You have not marked attendance yet today.' : <>You are marked <strong className="text-foreground">{KIND[today.kind].label.toLowerCase()}</strong>. You can change it until the end of the day.</>}
          </p>
          <div className="flex gap-2" role="group" aria-label="Mark today">
            {MARKS.map((m) => (
              <Button
                key={m.value}
                variant={today.kind === m.value ? 'default' : 'outline'}
                aria-pressed={today.kind === m.value}
                disabled={mark.isPending}
                onClick={() => mark.mutate({ status: m.value })}
              >
                {m.label}
              </Button>
            ))}
          </div>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">
          {today.kind === 'WEEKEND' && 'It is the weekend, so there is nothing to mark today.'}
          {today.kind === 'HOLIDAY' && `Today is a company holiday (${today.label}). There is nothing to mark.`}
          {today.kind === 'LEAVE' && `You are on approved ${today.label?.toLowerCase()} today.`}
          {today.kind === 'BEFORE_JOINING' && 'Your joining date is after today.'}
        </p>
      )}
    </Panel>
  )
}

function MonthPanel({ employeeId, onEmployeeChange }: { employeeId: number; onEmployeeChange: (id: number) => void }) {
  const { data: me } = useMe()
  const [month, setMonth] = useState(me!.today.slice(0, 7))
  const [editing, setEditing] = useState<MonthDay | null>(null)
  const mark = useMark()
  const qc = useQueryClient()
  const people = useQuery({
    queryKey: ['employees', 'picker'],
    queryFn: () => get<EmployeeListItem[]>('/api/employees'),
    enabled: canApprove(me),
  })
  const q = useQuery({
    queryKey: ['attendance', 'month', employeeId, month],
    queryFn: () => get<MonthView>(`/api/attendance/month${qs({ month, employee_id: employeeId })}`),
    placeholderData: keepPreviousData,
  })
  const clear = useMutation({
    mutationFn: (d: string) => api(`/api/attendance${qs({ employee_id: employeeId, date: d })}`, { method: 'DELETE' }),
    onSuccess: () => {
      toast.success('Mark cleared')
      setEditing(null)
      qc.invalidateQueries({ queryKey: ['attendance'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
    onError: (e) => toast.error(e.message),
  })
  const v = q.data
  const firstWeekday = v ? (parseDate(v.days[0].date).getDay() + 6) % 7 : 0 // Monday first
  const hr = isHR(me)

  return (
    <Panel
      title={v ? `${v.employee.id === me!.id ? 'My' : `${v.employee.name}'s`} month` : 'Month'}
      actions={
        <div className="flex flex-wrap items-center gap-2">
          {canApprove(me) && people.data && (
            <Select value={String(employeeId)} onValueChange={(id) => onEmployeeChange(Number(id))}>
              <SelectTrigger size="sm" className="w-52" aria-label="Person"><SelectValue /></SelectTrigger>
              <SelectContent>
                {people.data.map((p) => <SelectItem key={p.id} value={String(p.id)}>{p.name}{p.id === me!.id ? ' (me)' : ''}</SelectItem>)}
              </SelectContent>
            </Select>
          )}
          <div className="flex items-center gap-1">
            <Button variant="ghost" size="icon-sm" aria-label="Previous month" onClick={() => v && setMonth(v.prev_month)}><ChevronLeft /></Button>
            <span className="w-32 text-center text-sm font-medium">{fmtMonth(month)}</span>
            <Button variant="ghost" size="icon-sm" aria-label="Next month" onClick={() => v && setMonth(v.next_month)}><ChevronRight /></Button>
          </div>
        </div>
      }
    >
      {q.isLoading ? <Loading rows={4} /> : q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : v && (
        <>
          <dl className="mb-4 flex flex-wrap gap-x-6 gap-y-2 text-sm">
            {(['PRESENT', 'HALF_DAY', 'ABSENT', 'LEAVE', 'NOT_MARKED'] as const).map((k) => (
              <div key={k} className="flex items-baseline gap-1.5">
                <dt className="text-muted-foreground">{KIND[k].label}</dt>
                <dd className="font-semibold tabular">{v.summary[k] ?? 0}</dd>
              </div>
            ))}
            <div className="flex items-baseline gap-1.5"><dt className="text-muted-foreground">Working days</dt><dd className="font-semibold tabular">{v.summary.working_days}</dd></div>
          </dl>
          <div className="grid grid-cols-7 gap-1 text-xs sm:gap-1.5">
            {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => (
              <div key={d} className="pb-1 text-center font-medium text-muted-foreground">{d}</div>
            ))}
            {Array.from({ length: firstWeekday }).map((_, i) => <div key={`pad${i}`} />)}
            {v.days.map((d) => {
              const k = KIND[d.kind]
              const editable = hr ? d.can_mark : false
              const content = (
                <>
                  <span className={cn('font-semibold tabular', d.date === v.today && 'rounded-full bg-rail px-1.5 text-white')}>{parseDate(d.date).getDate()}</span>
                  <span className="mt-auto hidden truncate sm:block">{d.label && d.kind !== 'PRESENT' ? d.label : k.label}</span>
                  {d.pending_leave && <span className="hidden text-[10px] sm:block">leave pending</span>}
                </>
              )
              const cls = cn('flex h-14 flex-col items-start rounded-md border p-1.5 text-left sm:h-20 sm:p-2', k.cls)
              return editable ? (
                <button key={d.date} className={cn(cls, 'hover:ring-2 hover:ring-ring/40')} onClick={() => setEditing(d)} title={`${fmtDay(d.date)}: ${k.label || 'upcoming'}. Click to change.`}>
                  {content}
                </button>
              ) : (
                <div key={d.date} className={cls} title={`${fmtDay(d.date)}: ${d.label ?? (k.label || 'upcoming')}`}>{content}</div>
              )
            })}
          </div>
          {hr && <p className="mt-3 text-xs text-muted-foreground">As HR admin you can click any past working day to correct it.</p>}
        </>
      )}

      <Dialog open={Boolean(editing)} onOpenChange={(o) => !o && setEditing(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editing && fmtDay(editing.date)}</DialogTitle>
            <DialogDescription>{v?.employee.name}: currently {editing ? KIND[editing.kind].label.toLowerCase() : ''}.</DialogDescription>
          </DialogHeader>
          <div className="flex flex-wrap gap-2">
            {MARKS.map((m) => (
              <Button key={m.value} variant={editing?.kind === m.value ? 'default' : 'outline'} disabled={mark.isPending}
                onClick={() => editing && mark.mutate({ employee_id: employeeId, date: editing.date, status: m.value }, { onSuccess: () => setEditing(null) })}>
                {m.label}
              </Button>
            ))}
            {editing && editing.kind !== 'NOT_MARKED' && (
              <Button variant="ghost" className="text-absent" onClick={() => clear.mutate(editing.date)}>Clear mark</Button>
            )}
          </div>
        </DialogContent>
      </Dialog>
    </Panel>
  )
}

function RosterPanel() {
  const { data: me } = useMe()
  const [date, setDate] = useState(me!.today)
  const mark = useMark()
  const q = useQuery({
    queryKey: ['attendance', 'day', date],
    queryFn: () => get<Roster>(`/api/attendance/day${qs({ date })}`),
    placeholderData: keepPreviousData,
  })
  const r = q.data
  return (
    <Panel
      title={isHR(me) ? 'Everyone on one day' : 'My team on one day'}
      actions={
        <div className="flex items-center gap-2">
          <Label htmlFor="roster-date" className="text-sm text-muted-foreground">Date</Label>
          <Input id="roster-date" type="date" value={date} max={me!.today} onChange={(e) => e.target.value && setDate(e.target.value)} className="h-8 w-40" />
        </div>
      }
    >
      {q.isLoading ? <Loading /> : q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : r && (
        r.is_weekend || r.holiday ? (
          <EmptyState title={r.holiday ? `${fmtDay(r.date)} is a holiday: ${r.holiday}.` : `${fmtDay(r.date)} is a weekend.`}>Nobody marks attendance on this day.</EmptyState>
        ) : r.rows.length === 0 ? <EmptyState title="Nobody to show for this day." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="py-2 font-medium">Name</th><th className="py-2 font-medium">Department</th><th className="py-2 font-medium">Status</th>{isHR(me) && <th className="py-2 text-right font-medium">Set</th>}</tr></thead>
              <tbody>
                {r.rows.map((row) => (
                  <tr key={row.employee.id} className="border-b last:border-0">
                    <td className="py-2 pr-3 font-medium">{row.employee.name}</td>
                    <td className="py-2 pr-3 text-muted-foreground">{row.employee.department}</td>
                    <td className="py-2 pr-3">
                      <span className={cn('inline-flex rounded-full border px-2 py-0.5 text-xs font-medium', KIND[row.kind].cls)}>{row.label && row.kind === 'LEAVE' ? row.label : KIND[row.kind].label || 'Upcoming'}</span>
                      {row.pending_leave && <span className="ml-2 text-xs text-muted-foreground">leave pending</span>}
                    </td>
                    {isHR(me) && (
                      <td className="py-1.5 text-right">
                        {row.can_mark && (
                          <div className="inline-flex gap-1">
                            {MARKS.map((m) => (
                              <Button key={m.value} size="xs" variant={row.kind === m.value ? 'default' : 'outline'} disabled={mark.isPending}
                                onClick={() => mark.mutate({ employee_id: row.employee.id, date: r.date, status: m.value })}>{m.label}</Button>
                            ))}
                          </div>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </Panel>
  )
}
