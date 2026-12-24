import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ChevronLeft, ChevronRight, Plus, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { toast } from 'sonner'

import { del, get, post, qs } from '@/api/client'
import type { BalanceResponse, Holiday, LeavePreview, LeaveRequest, LeaveStatus, LeaveType } from '@/api/types'
import { BalanceTable } from '@/components/BalanceTable'
import { DayStrip, StatusPill } from '@/components/DayStrip'
import { EmptyState, ErrorState, FieldError, Loading, PageHeader, Panel, Spinner } from '@/components/states'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Textarea } from '@/components/ui/textarea'
import { canApprove, isHR, useMe } from '@/lib/auth'
import { fmtDate, fmtRange, fmtStamp, LEAVE_LABEL, parseDate, plural } from '@/lib/format'

function useDebounced<T>(value: T, ms = 350) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

function invalidateLeave(qc: ReturnType<typeof useQueryClient>) {
  qc.invalidateQueries({ queryKey: ['leave'] })
  qc.invalidateQueries({ queryKey: ['dashboard'] })
}

export function LeavePage() {
  const { data: me } = useMe()
  const today = me?.today ?? ''
  const thisYear = today ? parseDate(today).getFullYear() : new Date().getFullYear()
  const approver = canApprove(me)

  return (
    <>
      <PageHeader
        title="Leave"
        description="Casual leave is credited 1 day on the 1st of each month; sick leave is credited 8 days on 1 January. Weekends and company holidays are never charged."
      />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <ApplyPanel />
        <BalancePanel defaultYear={thisYear} />
      </div>
      <Tabs defaultValue={approver ? 'team' : 'mine'} className="mt-8">
        <TabsList>
          {approver && <TabsTrigger value="team">{isHR(me) ? 'Requests to decide' : 'My team'}</TabsTrigger>}
          <TabsTrigger value="mine">My requests</TabsTrigger>
          {isHR(me) && <TabsTrigger value="all">Everyone</TabsTrigger>}
          <TabsTrigger value="holidays">Holidays</TabsTrigger>
        </TabsList>
        {approver && (
          <TabsContent value="team" className="mt-4">
            <RequestList scope="team" defaultStatus="PENDING" />
          </TabsContent>
        )}
        <TabsContent value="mine" className="mt-4">
          <RequestList scope="mine" />
        </TabsContent>
        {isHR(me) && (
          <TabsContent value="all" className="mt-4">
            <RequestList scope="all" />
          </TabsContent>
        )}
        <TabsContent value="holidays" className="mt-4">
          <HolidaysPanel defaultYear={thisYear} />
        </TabsContent>
      </Tabs>
    </>
  )
}

function ApplyPanel() {
  const qc = useQueryClient()
  const [type, setType] = useState<LeaveType>('CASUAL')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [reason, setReason] = useState('')
  const ready = Boolean(start && end)
  const key = useDebounced({ type, start, end })
  const preview = useQuery({
    queryKey: ['leave', 'preview', key],
    queryFn: () => post<LeavePreview>('/api/leave/preview', { type: key.type, start_date: key.start, end_date: key.end }),
    enabled: Boolean(key.start && key.end),
    placeholderData: keepPreviousData,
  })
  const apply = useMutation({
    mutationFn: () => post<{ request: LeaveRequest; warnings: string[] }>('/api/leave/requests', { type, start_date: start, end_date: end, reason }),
    onSuccess: (res) => {
      toast.success(`Leave request sent: ${plural(res.request.days, 'day')} charged. It is now waiting for approval.`)
      res.warnings.forEach((w) => toast.warning(w))
      setStart('')
      setEnd('')
      setReason('')
      invalidateLeave(qc)
    },
  })
  const p = ready ? preview.data : undefined
  const stale = p && (p.start_date !== start || p.end_date !== end || p.type !== type)
  const holidays: Record<string, string> = {}
  p?.excluded.forEach((x) => {
    if (x.reason.startsWith('holiday: ')) holidays[x.date] = x.reason.slice(9)
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    apply.mutate()
  }

  return (
    <Panel title="Apply for leave">
      <form onSubmit={submit} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <Label htmlFor="leave-type">Type</Label>
            <Select value={type} onValueChange={(v) => setType(v as LeaveType)}>
              <SelectTrigger id="leave-type" className="mt-1.5 w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="CASUAL">Casual leave</SelectItem>
                <SelectItem value="SICK">Sick leave</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div>
            <Label htmlFor="start">First day</Label>
            <Input id="start" type="date" value={start} onChange={(e) => {
              setStart(e.target.value)
              if (!end || e.target.value > end) setEnd(e.target.value)
            }} className="mt-1.5" required />
          </div>
          <div>
            <Label htmlFor="end">Last day</Label>
            <Input id="end" type="date" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)} className="mt-1.5" required />
          </div>
        </div>

        <div aria-live="polite" className="min-h-[4.5rem] rounded-lg bg-muted/60 p-4">
          {!ready ? (
            <p className="text-sm text-muted-foreground">Choose the first and last day to see exactly which days will be charged.</p>
          ) : !p ? (
            <p className="flex items-center gap-2 text-sm text-muted-foreground"><Spinner /> Working out the days…</p>
          ) : (
            <div className={stale ? 'opacity-60 transition-opacity' : ''}>
              {p.calendar_days > 0 && (
                <DayStrip start={p.start_date} end={p.end_date} charged={p.charged_dates} holidays={holidays} legend />
              )}
              {p.summary && <p className="mt-3 text-sm font-medium">{p.summary}</p>}
              {p.by_year.length > 1 && (
                <p className="mt-1 text-sm text-muted-foreground">
                  {p.by_year.map((y) => `${plural(y.needed, 'day')} from ${y.year}`).join(', ')}. Each day uses the balance of its own year.
                </p>
              )}
              {p.ok && p.by_year.map((y) => (
                <p key={y.year} className="mt-1 text-sm text-muted-foreground">
                  {LEAVE_LABEL[p.type]} {y.year}: {y.available} available now, {y.available - y.needed} left after this request.
                </p>
              ))}
              {p.warnings.map((w) => (
                <p key={w} className="mt-2 flex gap-2 text-sm text-halfday"><AlertTriangle className="mt-0.5 size-4 shrink-0" /> {w}</p>
              ))}
              {p.error && <p className="mt-2 text-sm font-medium text-absent">{p.error}</p>}
            </div>
          )}
          {preview.error && <FieldError message={preview.error.message} />}
        </div>

        <div>
          <Label htmlFor="reason">Reason <span className="font-normal text-muted-foreground">(optional, seen by your manager and HR)</span></Label>
          <Textarea id="reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} rows={2} className="mt-1.5" />
        </div>
        <FieldError message={apply.error?.message} />
        <Button type="submit" disabled={!p?.ok || Boolean(stale) || apply.isPending}>
          {apply.isPending && <Spinner />} Apply for leave
        </Button>
      </form>
    </Panel>
  )
}

function BalancePanel({ defaultYear }: { defaultYear: number }) {
  const [year, setYear] = useState(defaultYear)
  const q = useQuery({
    queryKey: ['leave', 'balance', year],
    queryFn: () => get<BalanceResponse>(`/api/leave/balance${qs({ year })}`),
    placeholderData: keepPreviousData,
  })
  return (
    <Panel
      title="My balance"
      actions={
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" aria-label="Previous year" onClick={() => setYear(year - 1)}><ChevronLeft /></Button>
          <span className="w-12 text-center text-sm font-medium tabular">{year}</span>
          <Button variant="ghost" size="icon-sm" aria-label="Next year" onClick={() => setYear(year + 1)}><ChevronRight /></Button>
        </div>
      }
    >
      {q.isLoading ? <Loading rows={2} /> : q.error ? <ErrorState error={q.error} /> : (
        <>
          <BalanceTable balances={q.data!.balances} today={q.data!.today} />
          <p className="mt-4 text-xs leading-relaxed text-muted-foreground">{q.data!.note}</p>
        </>
      )}
    </Panel>
  )
}

function RequestList({ scope, defaultStatus = 'ALL' }: { scope: 'mine' | 'team' | 'all'; defaultStatus?: LeaveStatus | 'ALL' }) {
  const qc = useQueryClient()
  const [status, setStatus] = useState<LeaveStatus | 'ALL'>(defaultStatus)
  const [rejecting, setRejecting] = useState<LeaveRequest | null>(null)
  const [cancelling, setCancelling] = useState<LeaveRequest | null>(null)
  const [note, setNote] = useState('')
  const q = useQuery({
    queryKey: ['leave', 'requests', scope, status],
    queryFn: () => get<LeaveRequest[]>(`/api/leave/requests${qs({ scope, status: status === 'ALL' ? '' : status })}`),
  })
  const act = useMutation({
    mutationFn: ({ id, action, note }: { id: number; action: 'approve' | 'reject' | 'cancel'; note?: string }) =>
      post<LeaveRequest>(`/api/leave/requests/${id}/${action}`, { note: note ?? '' }),
    onSuccess: (r, v) => {
      toast.success(
        v.action === 'approve' ? `Approved ${r.employee.name}'s leave` : v.action === 'reject' ? `Rejected ${r.employee.name}'s leave; the days are returned` : 'Request cancelled; the days are returned',
      )
      setRejecting(null)
      setCancelling(null)
      setNote('')
      invalidateLeave(qc)
    },
    onError: (e) => toast.error(e.message),
  })

  return (
    <div>
      <div className="mb-3 flex items-center gap-2">
        <Label htmlFor={`status-${scope}`} className="text-sm text-muted-foreground">Show</Label>
        <Select value={status} onValueChange={(v) => setStatus(v as LeaveStatus | 'ALL')}>
          <SelectTrigger id={`status-${scope}`} className="w-40 bg-card" size="sm"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="ALL">All statuses</SelectItem>
            <SelectItem value="PENDING">Pending</SelectItem>
            <SelectItem value="APPROVED">Approved</SelectItem>
            <SelectItem value="REJECTED">Rejected</SelectItem>
            <SelectItem value="CANCELLED">Cancelled</SelectItem>
          </SelectContent>
        </Select>
      </div>
      {q.isLoading ? <Loading /> : q.error ? <ErrorState error={q.error} onRetry={() => q.refetch()} /> : q.data!.length === 0 ? (
        <EmptyState title={status === 'PENDING' ? 'Nothing is waiting for a decision.' : 'No leave requests here yet.'} />
      ) : (
        <ul className="divide-y rounded-xl border bg-card">
          {q.data!.map((r) => (
            <li key={r.id} className="grid gap-3 p-4 md:grid-cols-[minmax(0,1fr)_auto] md:items-start">
              <div className="min-w-0 space-y-2">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  {scope !== 'mine' && <span className="font-semibold">{r.employee.name}</span>}
                  <span className="font-medium">{LEAVE_LABEL[r.type]} leave</span>
                  <StatusPill status={r.status} />
                  <span className="text-sm text-muted-foreground">#{r.id}</span>
                </div>
                <p className="text-sm text-muted-foreground">
                  {fmtRange(r.start_date, r.end_date)}: {plural(r.days, 'working day')} charged
                </p>
                <DayStrip start={r.start_date} end={r.end_date} charged={r.charged_dates} status={r.status} size="sm" />
                {r.reason && <p className="text-sm"><span className="text-muted-foreground">Reason:</span> {r.reason}</p>}
                {(r.decided_by || r.cancelled_by) && (
                  <p className="text-sm text-muted-foreground">
                    {r.cancelled_by ? `Cancelled by ${r.cancelled_by.name}` : `${r.status === 'APPROVED' ? 'Approved' : 'Rejected'} by ${r.decided_by!.name}`}
                    {(r.cancelled_at || r.decided_at) && `, ${fmtStamp((r.cancelled_at || r.decided_at)!)}`}
                    {r.decision_note && `: “${r.decision_note}”`}
                  </p>
                )}
              </div>
              <div className="flex gap-2 md:justify-end">
                {r.can_decide && (
                  <>
                    <Button size="sm" variant="outline" onClick={() => setRejecting(r)}>Reject</Button>
                    <Button size="sm" disabled={act.isPending} onClick={() => act.mutate({ id: r.id, action: 'approve' })}>Approve</Button>
                  </>
                )}
                {r.can_cancel && (
                  <Button size="sm" variant="ghost" className="text-absent hover:text-absent" onClick={() => setCancelling(r)}>Cancel request</Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      <Dialog open={Boolean(rejecting)} onOpenChange={(o) => !o && setRejecting(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Reject {rejecting?.employee.name}'s leave?</DialogTitle>
            <DialogDescription>
              {rejecting && `${LEAVE_LABEL[rejecting.type]} leave, ${fmtRange(rejecting.start_date, rejecting.end_date)}. The ${plural(rejecting.days, 'day')} go back to their balance.`}
            </DialogDescription>
          </DialogHeader>
          <Label htmlFor="reject-note">Note for {rejecting?.employee.name.split(' ')[0]} <span className="font-normal text-muted-foreground">(optional)</span></Label>
          <Textarea id="reject-note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} rows={3} />
          <DialogFooter>
            <Button variant="outline" onClick={() => setRejecting(null)}>Keep pending</Button>
            <Button variant="destructive" disabled={act.isPending} onClick={() => rejecting && act.mutate({ id: rejecting.id, action: 'reject', note })}>Reject leave</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <AlertDialog open={Boolean(cancelling)} onOpenChange={(o) => !o && setCancelling(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Cancel this leave request?</AlertDialogTitle>
            <AlertDialogDescription>
              {cancelling && `${cancelling.employee.name}, ${LEAVE_LABEL[cancelling.type].toLowerCase()} leave, ${fmtRange(cancelling.start_date, cancelling.end_date)}. The ${plural(cancelling.days, 'day')} go back to the balance. This cannot be undone.`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep it</AlertDialogCancel>
            <AlertDialogAction onClick={() => cancelling && act.mutate({ id: cancelling.id, action: 'cancel' })}>Cancel request</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

function HolidaysPanel({ defaultYear }: { defaultYear: number }) {
  const { data: me } = useMe()
  const qc = useQueryClient()
  const [year, setYear] = useState(defaultYear)
  const [date, setDate] = useState('')
  const [name, setName] = useState('')
  const q = useQuery({
    queryKey: ['holidays', year],
    queryFn: () => get<{ holidays: Holiday[]; years_loaded: number[] }>(`/api/holidays${qs({ year })}`),
    placeholderData: keepPreviousData,
  })
  const add = useMutation({
    mutationFn: () => post<Holiday>('/api/holidays', { date, name }),
    onSuccess: () => { toast.success('Holiday added'); setDate(''); setName(''); qc.invalidateQueries({ queryKey: ['holidays'] }) },
  })
  const remove = useMutation({
    mutationFn: (id: number) => del(`/api/holidays/${id}`),
    onSuccess: () => { toast.success('Holiday removed'); qc.invalidateQueries({ queryKey: ['holidays'] }) },
    onError: (e) => toast.error(e.message),
  })
  const loaded = q.data?.years_loaded ?? []
  return (
    <Panel
      title={`Company holidays ${year}`}
      actions={
        <div className="flex items-center gap-1">
          <Button variant="ghost" size="icon-sm" aria-label="Previous year" onClick={() => setYear(year - 1)}><ChevronLeft /></Button>
          <span className="w-12 text-center text-sm font-medium tabular">{year}</span>
          <Button variant="ghost" size="icon-sm" aria-label="Next year" onClick={() => setYear(year + 1)}><ChevronRight /></Button>
        </div>
      }
    >
      {q.isLoading ? <Loading /> : q.error ? <ErrorState error={q.error} /> : q.data!.holidays.length === 0 ? (
        <EmptyState title={`No holidays are loaded for ${year}.`}>
          Leave in {year} skips weekends only.{loaded.length > 0 && ` Holiday lists are loaded for ${loaded.join(', ')}.`}
        </EmptyState>
      ) : (
        <ul className="divide-y text-sm">
          {q.data!.holidays.map((h) => {
            const weekend = ['Saturday', 'Sunday'].includes(h.weekday)
            return (
              <li key={h.id} className="flex items-center justify-between gap-3 py-2.5">
                <span className="w-44 shrink-0 tabular">{fmtDate(h.date)}, {h.weekday.slice(0, 3)}</span>
                <span className="flex-1">{h.name}{weekend && <span className="ml-2 text-xs text-muted-foreground">falls on a weekend</span>}</span>
                {isHR(me) && (
                  <Button variant="ghost" size="icon-sm" aria-label={`Remove ${h.name}`} onClick={() => remove.mutate(h.id)}><Trash2 /></Button>
                )}
              </li>
            )
          })}
        </ul>
      )}
      {isHR(me) && (
        <form onSubmit={(e) => { e.preventDefault(); add.mutate() }} className="mt-5 flex flex-wrap items-end gap-3 border-t pt-4">
          <div><Label htmlFor="h-date">Date</Label><Input id="h-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className="mt-1.5" /></div>
          <div className="min-w-48 flex-1"><Label htmlFor="h-name">Holiday name</Label><Input id="h-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} className="mt-1.5" /></div>
          <Button type="submit" variant="outline" disabled={!date || !name.trim() || add.isPending}><Plus /> Add holiday</Button>
          <FieldError message={add.error?.message} />
          <p className="w-full text-xs text-muted-foreground">Requests already made keep the days they were charged. To load a whole list, use Data import.</p>
        </form>
      )}
    </Panel>
  )
}
