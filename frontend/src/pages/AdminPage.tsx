import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FileSpreadsheet, FileText, Trash2, Upload } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'

import { del, get, upload } from '@/api/client'
import type { AuditEntry, DocumentInfo, EmployeeImportPlan, HolidayImportPlan, ImportIssue } from '@/api/types'
import { EmptyState, ErrorState, FieldError, Loading, PageHeader, Panel, Spinner } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { isHR, useMe } from '@/lib/auth'
import { fmtDate, fmtStamp, ROLE_LABEL } from '@/lib/format'
import type { Role } from '@/api/types'
import { cn } from '@/lib/utils'

export function AdminPage() {
  const { data: me } = useMe()
  if (!isHR(me)) return <ErrorState error={new Error('Data import is for HR admins only.')} />
  return (
    <>
      <PageHeader
        title="Data import"
        description="Load a new employee or holiday spreadsheet, replace the policy, job description or resumes, and see who changed what. Every file is checked first and nothing is saved until you apply it."
      />
      <Tabs defaultValue="employees">
        <TabsList>
          <TabsTrigger value="employees">Employee file</TabsTrigger>
          <TabsTrigger value="holidays">Holiday file</TabsTrigger>
          <TabsTrigger value="documents">Policy and resumes</TabsTrigger>
          <TabsTrigger value="audit">Audit log</TabsTrigger>
        </TabsList>
        <TabsContent value="employees" className="mt-4"><EmployeeImport /></TabsContent>
        <TabsContent value="holidays" className="mt-4"><HolidayImport /></TabsContent>
        <TabsContent value="documents" className="mt-4"><Documents /></TabsContent>
        <TabsContent value="audit" className="mt-4"><AuditLog /></TabsContent>
      </Tabs>
    </>
  )
}

function FilePicker({ id, accept, file, onFile }: { id: string; accept: string; file: File | null; onFile: (f: File | null) => void }) {
  const ref = useRef<HTMLInputElement>(null)
  return (
    <div className="flex flex-wrap items-center gap-3">
      <input ref={ref} id={id} type="file" accept={accept} className="sr-only" onChange={(e) => onFile(e.target.files?.[0] ?? null)} />
      <Button type="button" variant="outline" onClick={() => ref.current?.click()}><Upload /> Choose file</Button>
      <span className="text-sm text-muted-foreground">{file ? `${file.name} (${Math.ceil(file.size / 1024)} KB)` : 'No file chosen'}</span>
    </div>
  )
}

function Issues({ title, items, tone }: { title: string; items: ImportIssue[]; tone: 'error' | 'warn' }) {
  if (!items.length) return null
  return (
    <div className={cn('rounded-lg border p-4', tone === 'error' ? 'border-absent/30 bg-absent-soft' : 'border-halfday/30 bg-halfday-soft')}>
      <h3 className={cn('text-sm font-semibold', tone === 'error' ? 'text-absent' : 'text-halfday')}>{title} ({items.length})</h3>
      <ul className="mt-2 max-h-64 space-y-1 overflow-y-auto text-sm">
        {items.map((e, i) => (
          <li key={i} className="flex gap-3"><span className="w-16 shrink-0 tabular text-muted-foreground">{e.row ? `Row ${e.row}` : 'File'}</span><span>{e.message}</span></li>
        ))}
      </ul>
    </div>
  )
}

function Stat({ label, value }: { label: string; value: ReactNode }) {
  return <div><dt className="text-xs text-muted-foreground">{label}</dt><dd className="text-xl font-semibold tabular">{value}</dd></div>
}

function EmployeeImport() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [file, setFile] = useState<File | null>(null)
  const [mode, setMode] = useState<'merge' | 'replace'>('merge')
  const [deactivateMissing, setDeactivateMissing] = useState(false)
  const [confirm, setConfirm] = useState('')
  const [plan, setPlan] = useState<EmployeeImportPlan | null>(null)

  const send = (apply: boolean) => {
    const f = new FormData()
    f.append('file', file!)
    f.append('mode', mode)
    f.append('deactivate_missing', String(deactivateMissing))
    f.append('apply', String(apply))
    f.append('confirm', confirm)
    return upload<{ applied: boolean; plan: EmployeeImportPlan; summary?: Record<string, number>; logged_out?: boolean }>('/api/admin/import/employees', f)
  }
  const check = useMutation({ mutationFn: () => send(false), onSuccess: (r) => setPlan(r.plan) })
  const apply = useMutation({
    mutationFn: () => send(true),
    onSuccess: (r) => {
      const s = r.summary!
      toast.success(`Import applied: ${s.created} added, ${s.updated} updated, ${s.deactivated} deactivated`)
      setPlan(null)
      setFile(null)
      setConfirm('')
      if (r.logged_out) {
        qc.clear()
        qc.setQueryData(['me'], null)
        navigate('/login')
        return
      }
      qc.invalidateQueries()
    },
  })
  const reset = (fn: () => void) => { fn(); setPlan(null); check.reset(); apply.reset() }

  return (
    <div className="space-y-5">
      <Panel
        title={<span className="flex items-center gap-2"><FileSpreadsheet className="size-4" /> Upload an employee spreadsheet</span>}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="ghost" size="sm"><a href="/api/admin/export/employees"><Download /> Current employees</a></Button>
            <Button asChild variant="ghost" size="sm"><a href="/api/admin/template/employees"><Download /> Blank template</a></Button>
          </div>
        }
      >
        <div className="space-y-5">
          <p className="max-w-[75ch] text-sm text-muted-foreground">
            Excel (.xlsx) or CSV, one row per person. Needed columns: Full Name (or First and Last Name), Email and Date of Joining.
            Optional: Employee Code, Role (HR Admin, Manager, Employee), Department, Designation, Manager Code, Phone, Status.
            Column names are matched loosely, so “Emp ID” or “DOJ” work too. Text dates are read day first (05-01-2027 is 5 January).
          </p>
          <FilePicker id="emp-file" accept=".xlsx,.xlsm,.csv" file={file} onFile={(f) => reset(() => setFile(f))} />
          <fieldset className="space-y-3">
            <legend className="text-sm font-medium">What should happen to the current data?</legend>
            <label className="flex items-start gap-3 text-sm">
              <input type="radio" name="mode" className="mt-1 accent-primary" checked={mode === 'merge'} onChange={() => reset(() => setMode('merge'))} />
              <span><span className="font-medium">Update.</span> Match people by employee code (or email), change what differs and add new people. Leave, attendance and history are kept.</span>
            </label>
            {mode === 'merge' && (
              <label className="ml-7 flex items-center gap-2 text-sm">
                <Checkbox checked={deactivateMissing} onCheckedChange={(c) => reset(() => setDeactivateMissing(c === true))} />
                Deactivate people who are missing from the file
              </label>
            )}
            <label className="flex items-start gap-3 text-sm">
              <input type="radio" name="mode" className="mt-1 accent-primary" checked={mode === 'replace'} onChange={() => reset(() => setMode('replace'))} />
              <span><span className="font-medium">Replace everything.</span> Delete all employees with their leave, attendance and sessions, then load this file as a fresh start. Holidays and documents stay. Everyone is logged out.</span>
            </label>
          </fieldset>
          <Button disabled={!file || check.isPending} onClick={() => check.mutate()}>{check.isPending && <Spinner />} Check file</Button>
          <FieldError message={check.error?.message} />
        </div>
      </Panel>

      {plan && (
        <Panel title={`Check result for sheet “${plan.sheet}”`}>
          <div className="space-y-5">
            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-5">
              <Stat label="Rows read" value={plan.rows_read} />
              <Stat label="To add" value={plan.creates.length} />
              <Stat label="To update" value={plan.updates.length} />
              <Stat label="Unchanged" value={plan.unchanged} />
              <Stat label="To deactivate" value={plan.deactivations.length} />
            </dl>
            <p className="text-xs text-muted-foreground">Columns used: {Object.entries(plan.columns).map(([k, v]) => `${v} as ${k.replace('_', ' ')}`).join(', ')}.</p>
            <Issues title="Errors to fix before this file can be loaded" items={plan.errors} tone="error" />
            <Issues title="Please check" items={plan.warnings} tone="warn" />

            {plan.creates.length > 0 && (
              <details open={plan.creates.length <= 50}>
                <summary className="cursor-pointer text-sm font-medium">People to add ({plan.creates.length})</summary>
                <div className="mt-2 max-h-80 overflow-auto rounded-lg border">
                  <table className="w-full text-sm">
                    <thead className="sticky top-0 bg-muted text-left text-xs text-muted-foreground"><tr><th className="px-3 py-2 font-medium">Row</th><th className="px-3 py-2 font-medium">Code</th><th className="px-3 py-2 font-medium">Name</th><th className="px-3 py-2 font-medium">Role</th><th className="px-3 py-2 font-medium">Manager</th><th className="px-3 py-2 font-medium">Joined</th><th className="px-3 py-2 font-medium">Status</th></tr></thead>
                    <tbody>
                      {plan.creates.map((c) => (
                        <tr key={String(c.code)} className="border-t"><td className="px-3 py-1.5 tabular">{String(c.row)}</td><td className="px-3 py-1.5">{String(c.code)}</td><td className="px-3 py-1.5">{String(c.name)}</td><td className="px-3 py-1.5">{ROLE_LABEL[c.role as Role] ?? String(c.role)}</td><td className="px-3 py-1.5">{String(c.manager ?? '')}</td><td className="px-3 py-1.5 tabular">{String(c.joined_on)}</td><td className="px-3 py-1.5">{c.is_active ? 'Active' : 'Inactive'}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
            {plan.updates.length > 0 && (
              <details open>
                <summary className="cursor-pointer text-sm font-medium">Changes to existing people ({plan.updates.length})</summary>
                <ul className="mt-2 space-y-2 text-sm">
                  {plan.updates.map((u) => (
                    <li key={u.code} className="rounded-lg border p-3">
                      <p className="font-medium">{u.name} <span className="font-normal text-muted-foreground">({u.code}, row {u.row})</span></p>
                      <ul className="mt-1 text-muted-foreground">
                        {Object.entries(u.changes).map(([field, [from, to]]) => (
                          <li key={field}>{field.replace('_', ' ')}: <span className="line-through">{show(from)}</span> to <span className="text-foreground">{show(to)}</span></li>
                        ))}
                      </ul>
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {plan.deactivations.length > 0 && (
              <p className="text-sm"><span className="font-medium">Will be deactivated:</span> {plan.deactivations.map((d) => `${d.name} (${d.reason})`).join(', ')}.</p>
            )}

            {plan.can_apply ? (
              <div className="flex flex-wrap items-end gap-3 border-t pt-4">
                {plan.mode === 'replace' && (
                  <div>
                    <Label htmlFor="confirm">Type REPLACE to confirm</Label>
                    <Input id="confirm" value={confirm} onChange={(e) => setConfirm(e.target.value)} className="mt-1.5 w-48" autoComplete="off" />
                  </div>
                )}
                <Button
                  variant={plan.mode === 'replace' ? 'destructive' : 'default'}
                  disabled={apply.isPending || (plan.mode === 'replace' && confirm.trim().toUpperCase() !== 'REPLACE')}
                  onClick={() => apply.mutate()}
                >
                  {apply.isPending && <Spinner />} {plan.mode === 'replace' ? 'Delete current data and load this file' : 'Apply these changes'}
                </Button>
                <FieldError message={apply.error?.message} />
              </div>
            ) : (
              <p className="border-t pt-4 text-sm font-medium text-absent">Nothing can be loaded until the errors above are fixed. Edit the file and choose it again.</p>
            )}
          </div>
        </Panel>
      )}
    </div>
  )
}

function HolidayImport() {
  const qc = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [plan, setPlan] = useState<HolidayImportPlan | null>(null)
  const send = (apply: boolean) => {
    const f = new FormData()
    f.append('file', file!)
    f.append('apply', String(apply))
    return upload<{ applied: boolean; plan?: HolidayImportPlan; summary?: { years: number[]; total: number } }>('/api/admin/import/holidays', f)
  }
  const check = useMutation({ mutationFn: () => send(false), onSuccess: (r) => setPlan(r.plan!) })
  const apply = useMutation({
    mutationFn: () => send(true),
    onSuccess: (r) => {
      toast.success(`Holiday list for ${r.summary!.years.join(', ')} loaded (${r.summary!.total} holidays)`)
      setPlan(null)
      setFile(null)
      qc.invalidateQueries({ queryKey: ['holidays'] })
      qc.invalidateQueries({ queryKey: ['leave'] })
      qc.invalidateQueries({ queryKey: ['attendance'] })
    },
  })
  return (
    <div className="space-y-5">
      <Panel title="Upload a holiday spreadsheet" actions={<Button asChild variant="ghost" size="sm"><a href="/api/admin/export/holidays"><Download /> Current holidays</a></Button>}>
        <div className="space-y-4">
          <p className="max-w-[75ch] text-sm text-muted-foreground">
            Two columns: Date and Holiday. For every year that appears in the file, the file becomes that year's complete list. Leave already requested keeps the days it was charged.
          </p>
          <FilePicker id="hol-file" accept=".xlsx,.xlsm,.csv" file={file} onFile={(f) => { setFile(f); setPlan(null) }} />
          <Button disabled={!file || check.isPending} onClick={() => check.mutate()}>{check.isPending && <Spinner />} Check file</Button>
          <FieldError message={check.error?.message} />
        </div>
      </Panel>
      {plan && (
        <Panel title={`Holidays for ${plan.years.join(', ')}`}>
          <div className="space-y-4">
            <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              <Stat label="Added" value={plan.added.length} /><Stat label="Removed" value={plan.removed.length} /><Stat label="Renamed" value={plan.renamed.length} /><Stat label="Unchanged" value={plan.unchanged} />
            </dl>
            <Issues title="Errors" items={plan.errors} tone="error" />
            <Issues title="Please check" items={plan.warnings} tone="warn" />
            {plan.added.length > 0 && <p className="text-sm"><span className="font-medium">Added:</span> {plan.added.map((h) => `${fmtDate(h.date)} ${h.name}`).join('; ')}</p>}
            {plan.removed.length > 0 && <p className="text-sm"><span className="font-medium">Removed:</span> {plan.removed.map((h) => `${fmtDate(h.date)} ${h.name}`).join('; ')}</p>}
            {plan.can_apply ? (
              <Button disabled={apply.isPending} onClick={() => apply.mutate()}>{apply.isPending && <Spinner />} Load this holiday list</Button>
            ) : <p className="text-sm font-medium text-absent">Fix the errors above, then choose the file again.</p>}
            <FieldError message={apply.error?.message} />
          </div>
        </Panel>
      )}
    </div>
  )
}

const KIND_LABEL = { POLICY: 'Policy', JD: 'Job description', RESUME: 'Resume' } as const

function Documents() {
  const qc = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [kind, setKind] = useState<'POLICY' | 'JD' | 'RESUME'>('RESUME')
  const [title, setTitle] = useState('')
  const q = useQuery({ queryKey: ['admin', 'documents'], queryFn: () => get<DocumentInfo[]>('/api/admin/documents') })
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['admin', 'documents'] })
    qc.invalidateQueries({ queryKey: ['screening'] })
    qc.invalidateQueries({ queryKey: ['policy'] })
  }
  const add = useMutation({
    mutationFn: () => {
      const f = new FormData()
      f.append('file', file!)
      f.append('kind', kind)
      f.append('title', title)
      return upload<DocumentInfo>('/api/admin/documents', f)
    },
    onSuccess: (d) => { toast.success(`${KIND_LABEL[d.kind]} “${d.title}” uploaded`); setFile(null); setTitle(''); refresh() },
  })
  const remove = useMutation({ mutationFn: (id: number) => del(`/api/admin/documents/${id}`), onSuccess: () => { toast.success('Resume removed'); refresh() }, onError: (e) => toast.error(e.message) })
  return (
    <div className="space-y-5">
      <Panel title="Upload a PDF">
        <div className="space-y-4">
          <p className="max-w-[75ch] text-sm text-muted-foreground">A new policy or job description replaces the current one. Resumes are added to the list. The PDF must have selectable text; scanned images cannot be read.</p>
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <Label htmlFor="doc-kind">Type</Label>
              <Select value={kind} onValueChange={(k) => setKind(k as typeof kind)}>
                <SelectTrigger id="doc-kind" className="mt-1.5 w-44"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="RESUME">Resume</SelectItem><SelectItem value="JD">Job description</SelectItem><SelectItem value="POLICY">Policy</SelectItem></SelectContent>
              </Select>
            </div>
            <div className="min-w-56 flex-1"><Label htmlFor="doc-title">Title <span className="font-normal text-muted-foreground">(optional; defaults to the file name)</span></Label><Input id="doc-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} className="mt-1.5" /></div>
          </div>
          <FilePicker id="doc-file" accept=".pdf,application/pdf" file={file} onFile={setFile} />
          <Button disabled={!file || add.isPending} onClick={() => add.mutate()}>{add.isPending && <Spinner />} Upload</Button>
          <FieldError message={add.error?.message} />
        </div>
      </Panel>
      <Panel title="Current documents">
        {q.isLoading ? <Loading /> : q.error ? <ErrorState error={q.error} /> : q.data!.length === 0 ? <EmptyState title="No documents loaded." /> : (
          <ul className="divide-y text-sm">
            {q.data!.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                <span className="flex items-center gap-3">
                  <FileText className="size-4 text-muted-foreground" aria-hidden />
                  <span><span className="font-medium">{d.title}</span><span className="block text-xs text-muted-foreground">{KIND_LABEL[d.kind]}, {d.filename}, {d.pages} pages</span></span>
                </span>
                <span className="flex gap-1">
                  <Button asChild variant="ghost" size="sm"><a href={`/api/ai/documents/${d.id}/file`} target="_blank" rel="noreferrer">Open PDF</a></Button>
                  {d.kind === 'RESUME' && <Button variant="ghost" size="icon-sm" aria-label={`Remove ${d.title}`} onClick={() => remove.mutate(d.id)}><Trash2 /></Button>}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  )
}

function AuditLog() {
  const q = useQuery({ queryKey: ['admin', 'audit'], queryFn: () => get<AuditEntry[]>('/api/admin/audit?limit=100') })
  if (q.isLoading) return <Loading />
  if (q.error) return <ErrorState error={q.error} />
  if (!q.data!.length) return <EmptyState title="No changes recorded yet." >Role changes, deactivations, leave decisions and imports appear here.</EmptyState>
  return (
    <div className="overflow-x-auto rounded-xl border bg-card">
      <table className="w-full text-sm">
        <thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="px-4 py-2 font-medium">When</th><th className="px-4 py-2 font-medium">Who</th><th className="px-4 py-2 font-medium">What</th><th className="px-4 py-2 font-medium">Details</th></tr></thead>
        <tbody>
          {q.data!.map((a) => (
            <tr key={a.id} className="border-b align-top last:border-0">
              <td className="px-4 py-2 whitespace-nowrap tabular">{fmtStamp(a.created_at)}</td>
              <td className="px-4 py-2">{a.actor ?? 'System'}</td>
              <td className="px-4 py-2">{a.action.replaceAll('.', ' ').replaceAll('_', ' ')}{a.entity_id ? ` #${a.entity_id}` : ''}</td>
              <td className="px-4 py-2 text-xs text-muted-foreground">{describe(a)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function show(v: unknown): string {
  if (v === null || v === undefined || v === '') return '(empty)'
  if (typeof v === 'boolean') return v ? 'Active' : 'Inactive'
  return ROLE_LABEL[v as Role] ?? String(v)
}

function describe(a: AuditEntry): string {
  const b = a.before ?? {}
  const after = a.after ?? {}
  const keys = Array.from(new Set([...Object.keys(b), ...Object.keys(after)])).filter((k) => JSON.stringify(b[k]) !== JSON.stringify(after[k]))
  if (!a.before) return Object.entries(after).map(([k, v]) => `${k}: ${String(v)}`).join(', ')
  return keys.map((k) => `${k}: ${String(b[k] ?? '–')} to ${String(after[k] ?? '–')}`).join(', ')
}
