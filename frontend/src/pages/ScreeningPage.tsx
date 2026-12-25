import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, ListChecks, Minus, Play, Plus, Sparkles, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { get, post, put } from '@/api/client'
import type { ScreeningCell, ScreeningGrid } from '@/api/types'
import { AiOffBanner, EmptyState, ErrorState, HowItWorks, Loading, PageHeader, Panel, Spinner } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { isHR, useMe } from '@/lib/auth'
import { cn } from '@/lib/utils'

export function ScreeningPage() {
  const { data: me } = useMe()
  const qc = useQueryClient()
  const [editing, setEditing] = useState<string[] | null>(null)
  const [open, setOpen] = useState<{ candidate: string; requirement: string; cell: ScreeningCell } | null>(null)
  const q = useQuery({ queryKey: ['screening'], queryFn: () => get<ScreeningGrid>('/api/ai/screening'), enabled: isHR(me) })
  const setGrid = (g: ScreeningGrid) => qc.setQueryData(['screening'], g)
  const extract = useMutation({
    mutationFn: () => post<ScreeningGrid>('/api/ai/screening/requirements/extract'),
    onSuccess: (g) => { setGrid(g); toast.success(`${g.requirements.length} requirements extracted. Check them before screening.`) },
    onError: (e) => toast.error(e.message),
  })
  const save = useMutation({
    mutationFn: (reqs: string[]) => put<ScreeningGrid>('/api/ai/screening/requirements', { requirements: reqs }),
    onSuccess: (g) => { setGrid(g); setEditing(null); toast.success('Requirements saved. Screen the resumes again to use them.') },
    onError: (e) => toast.error(e.message),
  })
  const run = useMutation({
    mutationFn: () => post<{ screened: number; new_calls: number; errors: { title: string; message: string }[]; grid: ScreeningGrid }>('/api/ai/screening/run', {}),
    onSuccess: (r) => {
      setGrid(r.grid)
      if (r.errors.length) r.errors.forEach((e) => toast.error(`${e.title}: ${e.message}`))
      else toast.success(r.new_calls ? `Screened ${r.screened} resumes` : 'All resumes were already screened against these requirements')
    },
    onError: (e) => toast.error(e.message),
  })

  if (!isHR(me)) return <ErrorState error={new Error('Resume screening is for HR admins only.')} />
  if (q.isLoading) return <Loading rows={6} />
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />
  const g = q.data!
  const reqs = g.requirements
  const busy = extract.isPending || run.isPending

  return (
    <>
      <PageHeader
        title="Resume screening"
        description={`${g.job_description.title}: each resume is checked against the same list of requirements. A cell is marked supported only when the resume has a line that shows it, and that line is quoted. There is no overall score or ranking.`}
      />
      {!g.ai_enabled && <div className="mb-5"><AiOffBanner /></div>}
      <div className="mb-5">
        <HowItWorks
          llm="Extracts the requirement list from the job description (you can edit it), then reads each resume and says, per requirement, whether it is supported and which resume lines show it."
          rules="Reading the PDFs and numbering resume lines; keeping “Supported” only when a real resume line is cited, otherwise showing “Not shown in resume”; quoting the line word for word; the “6 of 12” count. There is no AI score or ranking."
        />
      </div>

      <Panel
        title={<span className="flex items-center gap-2"><ListChecks className="size-4" /> Requirements ({reqs.length})</span>}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" disabled={!g.ai_enabled || busy} onClick={() => extract.mutate()}>
              {extract.isPending ? <Spinner /> : <Sparkles />} {reqs.length ? 'Extract again from the job description' : 'Extract from the job description'}
            </Button>
            {!editing && (
              <Button variant="outline" size="sm" onClick={() => setEditing(reqs.length ? reqs.map((r) => r.text) : [''])}>
                {reqs.length ? 'Edit list' : 'Type them in'}
              </Button>
            )}
          </div>
        }
      >
        {editing ? (
          <div className="space-y-2">
            {editing.map((t, i) => (
              <div key={i} className="flex gap-2">
                <span className="w-8 pt-2 text-right text-sm text-muted-foreground tabular">R{i + 1}</span>
                <Input value={t} maxLength={300} onChange={(e) => setEditing(editing.map((x, j) => (j === i ? e.target.value : x)))} aria-label={`Requirement ${i + 1}`} />
                <Button variant="ghost" size="icon" aria-label={`Remove requirement ${i + 1}`} onClick={() => setEditing(editing.filter((_, j) => j !== i))}><Trash2 /></Button>
              </div>
            ))}
            <div className="flex flex-wrap justify-between gap-2 pt-2">
              <Button variant="outline" size="sm" onClick={() => setEditing([...editing, ''])} disabled={editing.length >= 25}><Plus /> Add requirement</Button>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" onClick={() => setEditing(null)}>Cancel</Button>
                <Button size="sm" disabled={save.isPending} onClick={() => save.mutate(editing.filter((x) => x.trim()))}>Save requirements</Button>
              </div>
            </div>
          </div>
        ) : reqs.length === 0 ? (
          <EmptyState title="No requirements yet.">
            {g.ai_enabled
              ? 'Extract them from the job description, then check and edit the list, or type them in yourself.'
              : 'The AI that extracts them is off, but you can type the requirements in yourself. Screening the resumes still needs the AI.'}
          </EmptyState>
        ) : (
          <ol className="grid gap-x-8 gap-y-1.5 text-sm md:grid-cols-2">
            {reqs.map((r, i) => (
              <li key={r.id} className="flex gap-2"><span className="w-7 shrink-0 text-muted-foreground tabular">R{i + 1}</span>{r.text}</li>
            ))}
          </ol>
        )}
      </Panel>

      <Panel
        className="mt-5"
        title={`Candidates (${g.candidates.length})`}
        actions={
          <Button size="sm" disabled={!g.ai_enabled || !reqs.length || busy || Boolean(editing)} onClick={() => run.mutate()}>
            {run.isPending ? <Spinner /> : <Play />} {run.isPending ? 'Screening, one resume at a time…' : 'Screen all resumes'}
          </Button>
        }
      >
        {g.candidates.length === 0 ? <EmptyState title="No resumes are loaded." >Upload resumes under Data import.</EmptyState> : !reqs.length ? (
          <p className="text-sm text-muted-foreground">{g.candidates.map((c) => c.title).join(', ')}. Set the requirements first.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-separate border-spacing-0 text-sm">
              <thead>
                <tr>
                  <th className="sticky left-0 z-10 min-w-48 bg-card py-2 pr-3 text-left text-xs font-medium text-muted-foreground">Requirement</th>
                  {g.candidates.map((c) => (
                    <th key={c.id} className="min-w-32 px-2 py-2 text-left align-bottom">
                      <span className="block font-semibold">{c.title}</span>
                      <span className="block text-xs font-normal text-muted-foreground">
                        {c.status === 'done' ? `${c.supported_count} of ${reqs.length} supported` : 'Not screened yet'}
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {reqs.map((r, i) => (
                  <tr key={r.id}>
                    <th scope="row" className="sticky left-0 z-10 border-t bg-card py-2 pr-3 text-left font-normal">
                      <span className="mr-1.5 text-muted-foreground tabular">R{i + 1}</span>{r.text}
                    </th>
                    {g.candidates.map((c) => {
                      const cell = c.cells[i]
                      if (!cell) return <td key={c.id} className="border-t px-2 py-2 text-muted-foreground">–</td>
                      const ok = cell.status === 'supported'
                      return (
                        <td key={c.id} className="border-t px-2 py-1.5">
                          <button
                            onClick={() => setOpen({ candidate: c.title, requirement: r.text, cell })}
                            className={cn(
                              'flex w-full items-center gap-1.5 rounded-md border px-2 py-1.5 text-left text-xs font-medium',
                              ok ? 'border-present/30 bg-present-soft text-present' : 'border-dashed border-input text-muted-foreground',
                            )}
                          >
                            {ok ? <Check className="size-3.5" /> : <Minus className="size-3.5" />}
                            {ok ? 'Supported' : 'Not shown in resume'}
                            {cell.overridden && <span className="sr-only">(changed by the server check)</span>}
                          </button>
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-4 text-xs text-muted-foreground">
          “Not shown in resume” means the resume does not show it, not that the candidate lacks it. The count is a plain tally, not an AI score.
          {(() => {
            const used = [...new Set(g.candidates.map((c) => c.model).filter(Boolean))]
            return used.length ? ` Answered by: ${used.join(', ')}.` : ''
          })()}
        </p>
      </Panel>

      <Dialog open={Boolean(open)} onOpenChange={(o) => !o && setOpen(null)}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>{open?.candidate}</DialogTitle>
            <DialogDescription>{open?.requirement}</DialogDescription>
          </DialogHeader>
          {open && (
            <div className="space-y-3 text-sm">
              <p className={cn('font-medium', open.cell.status === 'supported' ? 'text-present' : 'text-muted-foreground')}>
                {open.cell.status === 'supported' ? 'Supported by the resume' : 'Not shown in resume'}
              </p>
              {open.cell.quotes.map((q) => (
                <blockquote key={q.line} className="rounded-md bg-muted px-3 py-2">“{q.text}” <span className="text-xs text-muted-foreground">(resume line {q.line})</span></blockquote>
              ))}
              <p className="text-muted-foreground">{open.cell.reason}</p>
              {open.cell.overridden && (
                <p className="rounded-md bg-halfday-soft px-3 py-2 text-xs text-halfday">The server check changed the AI's answer here because no valid resume line backed it.</p>
              )}
            </div>
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}
