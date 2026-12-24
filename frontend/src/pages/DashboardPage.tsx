import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, X } from 'lucide-react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { get, post } from '@/api/client'
import type { Dashboard } from '@/api/types'
import { BalanceTable } from '@/components/BalanceTable'
import { EmptyState, ErrorState, Loading, PageHeader, Panel } from '@/components/states'
import { Button } from '@/components/ui/button'
import { canApprove, useMe } from '@/lib/auth'
import { fmtDate, fmtDay, fmtRange, LEAVE_LABEL, plural } from '@/lib/format'

const SEGMENTS = [
  { key: 'present', label: 'Present', cls: 'bg-present' },
  { key: 'half_day', label: 'Half day', cls: 'bg-halfday' },
  { key: 'on_leave', label: 'On leave', cls: 'bg-leave' },
  { key: 'absent', label: 'Absent', cls: 'bg-absent' },
  { key: 'not_marked', label: 'Not marked', cls: 'hatch bg-weekend' },
] as const

export function DashboardPage() {
  const { data: me } = useMe()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['dashboard'], queryFn: () => get<Dashboard>('/api/dashboard') })
  const decide = useMutation({
    mutationFn: ({ id, action }: { id: number; action: 'approve' | 'reject' }) =>
      post(`/api/leave/requests/${id}/${action}`, { note: '' }),
    onSuccess: (_, v) => {
      toast.success(v.action === 'approve' ? 'Leave approved' : 'Leave rejected')
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['leave'] })
    },
    onError: (e) => toast.error(e.message),
  })

  if (q.isLoading) return <Loading rows={5} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const d = q.data!
  const scopeText =
    d.scope === 'company'
      ? 'Whole company'
      : d.scope === 'team'
        ? `Your direct reports (${d.headcount.active} ${d.headcount.active === 1 ? 'person' : 'people'})`
        : 'Your own leave and attendance'
  const a = d.attendance_today
  const approver = canApprove(me)

  return (
    <>
      <PageHeader title="Dashboard" description={`${scopeText}. Figures as of ${fmtDay(d.today)}.`} />

      <div className="grid gap-5 lg:grid-cols-5">
        <Panel title="Today's attendance" className="lg:col-span-3">
          {a.non_working_reason ? (
            <p className="text-sm text-muted-foreground">
              {a.non_working_reason}: nobody is expected to mark attendance today.
            </p>
          ) : a.expected === 0 ? (
            <p className="text-sm text-muted-foreground">Nobody is expected today.</p>
          ) : (
            <>
              <p className="text-sm text-muted-foreground">
                <span className="text-2xl font-semibold text-rail tabular">{a.present + a.half_day}</span> of{' '}
                {a.expected} in today
              </p>
              <div className="mt-3 flex h-3 w-full overflow-hidden rounded-full bg-muted" aria-hidden>
                {SEGMENTS.map((s) =>
                  a[s.key] ? <div key={s.key} className={s.cls} style={{ width: `${(a[s.key] / a.expected) * 100}%` }} /> : null,
                )}
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-5">
                {SEGMENTS.map((s) => (
                  <div key={s.key}>
                    <dt className="flex items-center gap-1.5 text-muted-foreground">
                      <span className={`size-2.5 rounded-full ${s.cls}`} aria-hidden /> {s.label}
                    </dt>
                    <dd className="mt-0.5 text-lg font-semibold tabular">{a[s.key]}</dd>
                  </div>
                ))}
              </dl>
              <p className="mt-3 text-xs text-muted-foreground">
                “Not marked” means nobody has recorded attendance yet; it is not counted as absent.
              </p>
            </>
          )}
          <Link to="/attendance" className="mt-4 inline-block text-sm font-medium text-primary hover:underline">
            Open attendance
          </Link>
        </Panel>

        <Panel title={d.scope === 'company' ? 'Headcount' : d.scope === 'team' ? 'Team' : 'My balance'} className="lg:col-span-2">
          {d.scope === 'self' ? (
            <BalanceTable balances={d.my_balance} today={d.today} compact />
          ) : (
            <>
              <p className="text-sm text-muted-foreground">
                <span className="text-2xl font-semibold text-rail tabular">{d.headcount.active}</span> active
                {d.headcount.inactive > 0 && `, ${d.headcount.inactive} deactivated`}
              </p>
              <ul className="mt-4 space-y-2 text-sm">
                {Object.entries(d.headcount.by_department).map(([dept, n]) => (
                  <li key={dept} className="grid grid-cols-[1fr_auto] items-center gap-x-3">
                    <span className="truncate">{dept}</span>
                    <span className="tabular text-muted-foreground">{n}</span>
                    <span className="col-span-2 h-1.5 rounded-full bg-muted">
                      <span className="block h-full rounded-full bg-rail/70" style={{ width: `${(n / d.headcount.active) * 100}%` }} />
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Panel>

        <Panel
          title={approver ? `Waiting for your decision (${d.pending_approvals.count})` : `My pending requests (${d.pending_approvals.count})`}
          className="lg:col-span-3"
          actions={
            <Link to="/leave" className="text-sm font-medium text-primary hover:underline">
              {approver ? 'All requests' : 'Leave page'}
            </Link>
          }
        >
          {d.pending_approvals.count === 0 ? (
            <EmptyState title={approver ? 'Nothing waiting for a decision.' : 'You have no pending requests.'} />
          ) : (
            <ul className="divide-y">
              {d.pending_approvals.items.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                  <div>
                    <p className="font-medium">{approver ? r.employee.name : `${LEAVE_LABEL[r.type]} leave`}</p>
                    <p className="text-muted-foreground">
                      {approver && `${LEAVE_LABEL[r.type]}, `}
                      {fmtRange(r.start_date, r.end_date)}, {plural(r.days, 'day')} charged
                    </p>
                  </div>
                  {approver && (
                    <div className="flex gap-2">
                      <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => decide.mutate({ id: r.id, action: 'reject' })}>
                        <X /> Reject
                      </Button>
                      <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate({ id: r.id, action: 'approve' })}>
                        <Check /> Approve
                      </Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Panel>

        {d.scope !== 'self' && (
          <Panel title="My balance" className="lg:col-span-2">
            <BalanceTable balances={d.my_balance} today={d.today} compact />
          </Panel>
        )}

        {d.recent_joiners.length > 0 && (
          <Panel title="Joined this year" className="lg:col-span-5">
            <ul className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
              {d.recent_joiners.map((j) => (
                <li key={j.id}>
                  <Link to={`/employees/${j.id}`} className="font-medium hover:underline">
                    {j.name}
                  </Link>
                  <span className="text-muted-foreground">, {j.department}, joined {fmtDate(j.joined_on)}</span>
                </li>
              ))}
            </ul>
          </Panel>
        )}
      </div>
    </>
  )
}
