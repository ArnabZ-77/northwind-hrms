import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { KeyRound, Pencil, UserCheck, UserX } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'

import { ApiError, get, patch, post, qs } from '@/api/client'
import type { BalanceResponse, EmployeeDetail, LeaveRequest } from '@/api/types'
import { BalanceTable } from '@/components/BalanceTable'
import { DayStrip, StatusPill } from '@/components/DayStrip'
import { EmployeeForm, type EmployeeFormValues } from '@/components/EmployeeForm'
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
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { isHR, useMe } from '@/lib/auth'
import { fmtDate, fmtRange, LEAVE_LABEL, plural, ROLE_LABEL } from '@/lib/format'

export function EmployeeDetailPage() {
  const { id } = useParams()
  const { data: me } = useMe()
  const qc = useQueryClient()
  const hr = isHR(me)
  const self = me?.id === Number(id)
  const [editing, setEditing] = useState(false)
  const [confirm, setConfirm] = useState<'deactivate' | 'reactivate' | null>(null)
  const [pwOpen, setPwOpen] = useState(false)

  const q = useQuery({ queryKey: ['employees', 'detail', id], queryFn: () => get<EmployeeDetail>(`/api/employees/${id}`) })
  const e = q.data
  const balance = useQuery({
    queryKey: ['leave', 'balance', 'employee', id],
    queryFn: () => get<BalanceResponse>(`/api/leave/balance${qs({ employee_id: id })}`),
    enabled: Boolean(e),
  })
  const leaveScope = self ? 'mine' : hr ? 'all' : 'team'
  const leave = useQuery({
    queryKey: ['leave', 'requests', leaveScope, 'employee', id],
    queryFn: () => get<LeaveRequest[]>(`/api/leave/requests${qs({ scope: leaveScope, employee_id: self ? undefined : id })}`),
    enabled: Boolean(e),
  })

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['employees'] })
    qc.invalidateQueries({ queryKey: ['dashboard'] })
    qc.invalidateQueries({ queryKey: ['leave'] })
  }
  const save = useMutation({
    mutationFn: (body: Partial<EmployeeFormValues>) => patch<EmployeeDetail>(`/api/employees/${id}`, body),
    onSuccess: () => {
      toast.success('Changes saved')
      setEditing(false)
      refresh()
      if (self) qc.invalidateQueries({ queryKey: ['me'] })
    },
  })
  const toggle = useMutation({
    mutationFn: (action: 'deactivate' | 'reactivate') => post<{ warnings: string[] }>(`/api/employees/${id}/${action}`),
    onSuccess: (res, action) => {
      toast.success(action === 'deactivate' ? `${e?.name} is deactivated and has been logged out` : `${e?.name} can log in again`)
      res.warnings.forEach((w) => toast.warning(w, { duration: 8000 }))
      setConfirm(null)
      refresh()
    },
    onError: (err) => {
      toast.error(err.message)
      setConfirm(null)
    },
  })

  if (q.isLoading) return <Loading rows={5} />
  if (q.error) return <ErrorState error={q.error} />
  if (!e) return null

  const full = e.access === 'full'
  return (
    <>
      <PageHeader
        title={e.name}
        description={
          <>
            {e.designation || ROLE_LABEL[e.role]}
            {e.department && `, ${e.department}`}
            {!e.is_active && <span className="ml-2 rounded-full bg-absent-soft px-2 py-0.5 text-xs font-medium text-absent">Deactivated</span>}
          </>
        }
        actions={
          <>
            {(hr || self) && full && (
              <Button variant="outline" onClick={() => setEditing(true)}><Pencil /> {hr ? 'Edit' : 'Edit contact details'}</Button>
            )}
            {(self || hr) && (
              <Button variant="outline" onClick={() => setPwOpen(true)}><KeyRound /> {self ? 'Change password' : 'Reset password'}</Button>
            )}
            {hr && !self && (e.is_active ? (
              <Button variant="destructive" onClick={() => setConfirm('deactivate')}><UserX /> Deactivate</Button>
            ) : (
              <Button variant="outline" onClick={() => setConfirm('reactivate')}><UserCheck /> Reactivate</Button>
            ))}
          </>
        }
      />

      <div className="grid gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Panel title="Details">
          <dl className="grid gap-x-6 gap-y-4 text-sm sm:grid-cols-2">
            <Item label="Employee code" value={e.code} />
            <Item label="Email" value={e.email} />
            <Item label="Role" value={ROLE_LABEL[e.role]} />
            <Item label="Manager" value={e.manager ? (hr || me?.id === e.manager.id ? <Link className="hover:underline" to={`/employees/${e.manager.id}`}>{e.manager.name}</Link> : e.manager.name) : 'None'} />
            <Item label="Joined" value={fmtDate(e.joined_on)} />
            {full && <Item label="Phone" value={e.phone || 'Not given'} />}
            {full && <Item label="Emergency contact" value={e.emergency_contact || 'Not given'} />}
            {full && <Item label="Address" value={e.address || 'Not given'} wide />}
          </dl>
          {!full && <p className="mt-4 text-xs text-muted-foreground">As their manager you see basic details only. Contact details are visible to the person and HR.</p>}
          {full && e.direct_reports.length > 0 && (
            <div className="mt-5 border-t pt-4">
              <h3 className="text-sm font-medium text-muted-foreground">Direct reports ({e.direct_reports.length})</h3>
              <ul className="mt-2 flex flex-wrap gap-2">
                {e.direct_reports.map((r) => (
                  <li key={r.id}><Link to={`/employees/${r.id}`} className="inline-block rounded-full border px-3 py-1 text-sm hover:bg-accent">{r.name}</Link></li>
                ))}
              </ul>
            </div>
          )}
        </Panel>

        <Panel title="Leave balance">
          {balance.isLoading ? <Loading rows={2} /> : balance.error ? <ErrorState error={balance.error} /> : (
            <BalanceTable balances={balance.data!.balances} today={balance.data!.today} />
          )}
        </Panel>
      </div>

      <Panel title="Leave requests" className="mt-5">
        {leave.isLoading ? <Loading /> : leave.error ? <ErrorState error={leave.error} /> : leave.data!.length === 0 ? (
          <EmptyState title="No leave requests yet." />
        ) : (
          <ul className="divide-y">
            {leave.data!.slice(0, 10).map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <div className="space-y-1.5">
                  <p><span className="font-medium">{LEAVE_LABEL[r.type]}</span>, {fmtRange(r.start_date, r.end_date)}, {plural(r.days, 'day')} charged</p>
                  <DayStrip start={r.start_date} end={r.end_date} charged={r.charged_dates} status={r.status} size="sm" />
                </div>
                <StatusPill status={r.status} />
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Dialog open={editing} onOpenChange={setEditing}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{hr ? `Edit ${e.name}` : 'Edit contact details'}</DialogTitle>
            <DialogDescription>{hr ? 'Role, manager and joining-date changes are recorded in the audit log.' : 'Your phone, address and emergency contact. Ask HR to change anything else.'}</DialogDescription>
          </DialogHeader>
          {hr ? (
            <EmployeeForm mode="edit" initial={e} onSubmit={(v) => Object.keys(v).length ? save.mutate(v) : setEditing(false)} pending={save.isPending} error={save.error} onCancel={() => setEditing(false)} />
          ) : (
            <ContactForm e={e} onSubmit={(v) => save.mutate(v)} pending={save.isPending} error={save.error} onCancel={() => setEditing(false)} />
          )}
        </DialogContent>
      </Dialog>

      <PasswordDialog open={pwOpen} onOpenChange={setPwOpen} employee={e} self={self} />

      <AlertDialog open={Boolean(confirm)} onOpenChange={(o) => !o && setConfirm(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{confirm === 'deactivate' ? `Deactivate ${e.name}?` : `Reactivate ${e.name}?`}</AlertDialogTitle>
            <AlertDialogDescription>
              {confirm === 'deactivate'
                ? 'They are logged out at once and cannot log in. Their pending leave requests are cancelled. Their records, attendance and approved leave stay.'
                : 'They will be able to log in again with their existing password.'}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep as is</AlertDialogCancel>
            <AlertDialogAction onClick={() => confirm && toggle.mutate(confirm)}>{confirm === 'deactivate' ? 'Deactivate' : 'Reactivate'}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}

function Item({ label, value, wide }: { label: string; value: React.ReactNode; wide?: boolean }) {
  return (
    <div className={wide ? 'sm:col-span-2' : ''}>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 break-words">{value}</dd>
    </div>
  )
}

function ContactForm({ e, onSubmit, pending, error, onCancel }: { e: EmployeeDetail; onSubmit: (v: Partial<EmployeeFormValues>) => void; pending: boolean; error: Error | null; onCancel: () => void }) {
  const [phone, setPhone] = useState(e.phone ?? '')
  const [address, setAddress] = useState(e.address ?? '')
  const [emergency, setEmergency] = useState(e.emergency_contact ?? '')
  const fieldError = (f: string) => (error instanceof ApiError ? error.errors.find((x) => x.field === f)?.message : undefined)
  return (
    <form onSubmit={(ev) => { ev.preventDefault(); onSubmit({ phone, address, emergency_contact: emergency }) }} className="space-y-4">
      <div><Label htmlFor="c-phone">Phone</Label><Input id="c-phone" type="tel" value={phone} onChange={(ev) => setPhone(ev.target.value)} maxLength={30} className="mt-1.5" /><FieldError message={fieldError('phone')} /></div>
      <div><Label htmlFor="c-emerg">Emergency contact</Label><Input id="c-emerg" value={emergency} onChange={(ev) => setEmergency(ev.target.value)} maxLength={200} className="mt-1.5" /></div>
      <div><Label htmlFor="c-addr">Address</Label><Textarea id="c-addr" value={address} onChange={(ev) => setAddress(ev.target.value)} maxLength={300} rows={3} className="mt-1.5" /></div>
      {error && !fieldError('phone') && <FieldError message={error.message} />}
      <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={onCancel}>Cancel</Button><Button type="submit" disabled={pending}>{pending && <Spinner />} Save changes</Button></div>
    </form>
  )
}

function PasswordDialog({ open, onOpenChange, employee, self }: { open: boolean; onOpenChange: (o: boolean) => void; employee: EmployeeDetail; self: boolean }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const m = useMutation({
    mutationFn: () => (self ? post('/api/auth/password', { current_password: current, new_password: next }) : post(`/api/employees/${employee.id}/password`, { new_password: next })),
    onSuccess: () => {
      toast.success(self ? 'Password changed. Your other sessions were logged out.' : `Password reset. ${employee.name} has been logged out everywhere.`)
      setCurrent('')
      setNext('')
      onOpenChange(false)
    },
  })
  const submit = (ev: FormEvent) => { ev.preventDefault(); m.mutate() }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{self ? 'Change your password' : `Reset ${employee.name}'s password`}</DialogTitle>
          <DialogDescription>{self ? 'Use at least 8 characters.' : 'Set a temporary password and share it privately. They can change it after logging in.'}</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          {self && <div><Label htmlFor="pw-cur">Current password</Label><Input id="pw-cur" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} className="mt-1.5" /></div>}
          <div><Label htmlFor="pw-new">New password</Label><Input id="pw-new" type={self ? 'password' : 'text'} autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} className="mt-1.5" /></div>
          <FieldError message={m.error?.message} />
          <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit" disabled={m.isPending || next.length < 8 || (self && !current)}>{m.isPending && <Spinner />} {self ? 'Change password' : 'Reset password'}</Button></div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
