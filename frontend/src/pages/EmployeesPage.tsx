import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'

import { get, post, qs } from '@/api/client'
import type { EmployeeDetail, EmployeeListItem } from '@/api/types'
import { EmployeeForm, type EmployeeFormValues } from '@/components/EmployeeForm'
import { EmptyState, ErrorState, Loading, PageHeader } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { isHR, useMe } from '@/lib/auth'
import { fmtDate, ROLE_LABEL } from '@/lib/format'
import { cn } from '@/lib/utils'

export function EmployeesPage() {
  const { data: me } = useMe()
  const hr = isHR(me)
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [status, setStatus] = useState<'active' | 'inactive' | 'all'>('active')
  const [adding, setAdding] = useState(false)
  useEffect(() => {
    const t = setTimeout(() => setQ(search), 250)
    return () => clearTimeout(t)
  }, [search])
  const list = useQuery({
    queryKey: ['employees', 'list', q, status],
    queryFn: () => get<EmployeeListItem[]>(`/api/employees${qs({ q, status })}`),
    placeholderData: keepPreviousData,
  })
  const create = useMutation({
    mutationFn: (body: Partial<EmployeeFormValues>) => post<EmployeeDetail>('/api/employees', body),
    onSuccess: (e) => {
      toast.success(`${e.name} added as ${e.code}`)
      setAdding(false)
      qc.invalidateQueries({ queryKey: ['employees'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      navigate(`/employees/${e.id}`)
    },
  })

  return (
    <>
      <PageHeader
        title={hr ? 'Employees' : 'My team'}
        description={hr ? 'Search by name, email or employee code. Deactivated people cannot log in, but their records and history stay.' : 'You and the people who report directly to you.'}
        actions={hr && <Button onClick={() => setAdding(true)}><Plus /> Add employee</Button>}
      />
      <div className="mb-4 flex flex-wrap gap-3">
        <div className="relative min-w-64 flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input aria-label="Search people" placeholder="Search name, email or code" value={search} onChange={(e) => setSearch(e.target.value)} className="h-9 bg-card pl-9" />
        </div>
        <Select value={status} onValueChange={(s) => setStatus(s as typeof status)}>
          <SelectTrigger className="w-40 bg-card" aria-label="Status"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="active">Active</SelectItem>
            <SelectItem value="inactive">Deactivated</SelectItem>
            <SelectItem value="all">Everyone</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {list.isLoading ? <Loading rows={6} /> : list.error ? <ErrorState error={list.error} onRetry={() => list.refetch()} /> : list.data!.length === 0 ? (
        <EmptyState title={q ? `Nobody matches “${q}”.` : 'Nobody to show.'}>{q && 'Check the spelling, or search by employee code.'}</EmptyState>
      ) : (
        <div className="overflow-x-auto rounded-xl border bg-card">
          <table className="w-full text-sm">
            <caption className="sr-only">{list.data!.length} people</caption>
            <thead>
              <tr className="border-b text-left text-xs text-muted-foreground">
                <th className="px-4 py-2.5 font-medium">Name</th>
                <th className="px-4 py-2.5 font-medium">Code</th>
                <th className="px-4 py-2.5 font-medium">Role</th>
                <th className="px-4 py-2.5 font-medium">Department</th>
                <th className="px-4 py-2.5 font-medium">Manager</th>
                <th className="px-4 py-2.5 font-medium">Joined</th>
              </tr>
            </thead>
            <tbody>
              {list.data!.map((e) => (
                <tr key={e.id} className={cn('border-b last:border-0 hover:bg-accent/50', !e.is_active && 'text-muted-foreground')}>
                  <td className="px-4 py-2.5">
                    <Link to={`/employees/${e.id}`} className="font-medium text-foreground hover:underline">{e.name}</Link>
                    {!e.is_active && <span className="ml-2 rounded-full bg-muted px-2 py-0.5 text-xs">Deactivated</span>}
                    <span className="block text-xs text-muted-foreground">{e.designation || e.email}</span>
                  </td>
                  <td className="px-4 py-2.5 tabular">{e.code}</td>
                  <td className="px-4 py-2.5">{ROLE_LABEL[e.role]}{e.direct_report_count > 0 && <span className="text-muted-foreground"> ({e.direct_report_count} reports)</span>}</td>
                  <td className="px-4 py-2.5">{e.department}</td>
                  <td className="px-4 py-2.5">{e.manager?.name ?? <span className="text-muted-foreground">None</span>}</td>
                  <td className="px-4 py-2.5 whitespace-nowrap tabular">{fmtDate(e.joined_on)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>Add employee</DialogTitle>
            <DialogDescription>They can log in straight away with the email and first password you set here.</DialogDescription>
          </DialogHeader>
          <EmployeeForm mode="create" onSubmit={(v) => create.mutate(v)} pending={create.isPending} error={create.error} onCancel={() => setAdding(false)} />
        </DialogContent>
      </Dialog>
    </>
  )
}
