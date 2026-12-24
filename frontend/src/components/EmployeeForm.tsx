import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent, type ReactNode } from 'react'

import { ApiError, get } from '@/api/client'
import type { EmployeeDetail, Role } from '@/api/types'
import { FieldError, Spinner } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Textarea } from '@/components/ui/textarea'

interface Options {
  managers: { id: number; code: string; name: string; role: Role }[]
  departments: string[]
  next_code: string
}

export type EmployeeFormValues = {
  code: string
  name: string
  email: string
  role: Role
  department: string
  designation: string
  manager_id: number | null
  joined_on: string
  phone: string
  address: string
  emergency_contact: string
  password: string
}

function Field({ id, label, children, error, hint }: { id: string; label: string; children: ReactNode; error?: string; hint?: string }) {
  return (
    <div>
      <Label htmlFor={id}>{label}</Label>
      <div className="mt-1.5">{children}</div>
      {hint && !error && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
      <FieldError message={error} />
    </div>
  )
}

/** HR admin form, used for both adding and editing a person. */
export function EmployeeForm({
  initial,
  mode,
  onSubmit,
  pending,
  error,
  onCancel,
}: {
  initial?: EmployeeDetail
  mode: 'create' | 'edit'
  onSubmit: (values: Partial<EmployeeFormValues>) => void
  pending: boolean
  error: Error | null
  onCancel: () => void
}) {
  const options = useQuery({ queryKey: ['employees', 'options'], queryFn: () => get<Options>('/api/employees/options') })
  const [v, setV] = useState<EmployeeFormValues>({
    code: initial?.code ?? '',
    name: initial?.name ?? '',
    email: initial?.email ?? '',
    role: initial?.role ?? 'EMPLOYEE',
    department: initial?.department ?? '',
    designation: initial?.designation ?? '',
    manager_id: initial?.manager?.id ?? null,
    joined_on: initial?.joined_on ?? '',
    phone: initial?.phone ?? '',
    address: initial?.address ?? '',
    emergency_contact: initial?.emergency_contact ?? '',
    password: '',
  })
  const set = <K extends keyof EmployeeFormValues>(k: K, val: EmployeeFormValues[K]) => setV((s) => ({ ...s, [k]: val }))
  const fieldErrors: Record<string, string> = {}
  if (error instanceof ApiError) {
    error.errors.forEach((e) => (fieldErrors[e.field] = e.message))
    const body = error.body as { field?: string } | null
    if (body?.field) fieldErrors[body.field] = error.message
  }
  const generalError = error && !Object.keys(fieldErrors).length ? error.message : null

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (mode === 'create') {
      onSubmit({ ...v, code: v.code.trim() || undefined } as Partial<EmployeeFormValues>)
    } else {
      const { password: _pw, code: _code, ...rest } = v
      void _pw
      void _code
      // Send only what changed.
      const changed: Record<string, unknown> = {}
      for (const [k, val] of Object.entries(rest)) {
        const before = k === 'manager_id' ? (initial?.manager?.id ?? null) : (initial as unknown as Record<string, unknown>)?.[k] ?? ''
        if (val !== before) changed[k] = val
      }
      onSubmit(changed as Partial<EmployeeFormValues>)
    }
  }

  const managers = (options.data?.managers ?? []).filter((m) => m.id !== initial?.id)

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field id="f-name" label="Full name" error={fieldErrors.name}>
          <Input id="f-name" value={v.name} onChange={(e) => set('name', e.target.value)} maxLength={120} required />
        </Field>
        <Field id="f-email" label="Work email" error={fieldErrors.email}>
          <Input id="f-email" type="email" value={v.email} onChange={(e) => set('email', e.target.value)} required />
        </Field>
        {mode === 'create' && (
          <Field id="f-code" label="Employee code" hint={`Leave blank to use ${options.data?.next_code ?? 'the next code'}.`} error={fieldErrors.code}>
            <Input id="f-code" value={v.code} onChange={(e) => set('code', e.target.value)} maxLength={20} placeholder={options.data?.next_code} />
          </Field>
        )}
        <Field id="f-role" label="Role" error={fieldErrors.role} hint="Managers decide leave for their direct reports; HR admins can do everything.">
          <Select value={v.role} onValueChange={(r) => set('role', r as Role)}>
            <SelectTrigger id="f-role" className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="EMPLOYEE">Employee</SelectItem>
              <SelectItem value="MANAGER">Manager</SelectItem>
              <SelectItem value="HR_ADMIN">HR admin</SelectItem>
            </SelectContent>
          </Select>
        </Field>
        <Field id="f-dept" label="Department" error={fieldErrors.department}>
          <Input id="f-dept" list="departments" value={v.department} onChange={(e) => set('department', e.target.value)} maxLength={80} />
          <datalist id="departments">{options.data?.departments.map((d) => <option key={d} value={d} />)}</datalist>
        </Field>
        <Field id="f-desig" label="Designation" error={fieldErrors.designation}>
          <Input id="f-desig" value={v.designation} onChange={(e) => set('designation', e.target.value)} maxLength={120} />
        </Field>
        <Field id="f-mgr" label="Manager" error={fieldErrors.manager_id}>
          <Select value={v.manager_id ? String(v.manager_id) : 'none'} onValueChange={(m) => set('manager_id', m === 'none' ? null : Number(m))}>
            <SelectTrigger id="f-mgr" className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="none">No manager</SelectItem>
              {managers.map((m) => <SelectItem key={m.id} value={String(m.id)}>{m.name} ({m.code})</SelectItem>)}
            </SelectContent>
          </Select>
        </Field>
        <Field id="f-joined" label="Joining date" error={fieldErrors.joined_on} hint="Leave is pro-rated from this date; joining on or before the 15th counts that month.">
          <Input id="f-joined" type="date" value={v.joined_on} onChange={(e) => set('joined_on', e.target.value)} required />
        </Field>
        <Field id="f-phone" label="Phone" error={fieldErrors.phone}>
          <Input id="f-phone" type="tel" value={v.phone} onChange={(e) => set('phone', e.target.value)} maxLength={30} />
        </Field>
        <Field id="f-emerg" label="Emergency contact" error={fieldErrors.emergency_contact}>
          <Input id="f-emerg" value={v.emergency_contact} onChange={(e) => set('emergency_contact', e.target.value)} maxLength={200} />
        </Field>
      </div>
      <Field id="f-addr" label="Address" error={fieldErrors.address}>
        <Textarea id="f-addr" value={v.address} onChange={(e) => set('address', e.target.value)} maxLength={300} rows={2} />
      </Field>
      {mode === 'create' && (
        <Field id="f-pw" label="First password" hint="At least 8 characters. Share it with the person privately; they can change it on their profile." error={fieldErrors.password}>
          <Input id="f-pw" type="text" autoComplete="new-password" value={v.password} onChange={(e) => set('password', e.target.value)} />
        </Field>
      )}
      <FieldError message={generalError} />
      <div className="flex justify-end gap-2 pt-2">
        <Button type="button" variant="outline" onClick={onCancel}>Cancel</Button>
        <Button type="submit" disabled={pending}>{pending && <Spinner />} {mode === 'create' ? 'Add employee' : 'Save changes'}</Button>
      </div>
    </form>
  )
}
