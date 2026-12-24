import { useMutation, useQuery } from '@tanstack/react-query'
import { BookOpenText, CircleHelp, Quote, Send } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { get, post } from '@/api/client'
import type { PolicyAnswer, PolicyDocument } from '@/api/types'
import { AiOffBanner, ErrorState, FieldError, HowItWorks, Loading, PageHeader, Panel, Spinner } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { useMe } from '@/lib/auth'
import { cn } from '@/lib/utils'

const EXAMPLES = [
  'How much notice do I need to give before taking leave?',
  'How many days of bereavement leave are there?',
  'Can personal leave be carried over to next year?',
  'What happens if I have to work on a holiday?',
]

type Turn = { id: number; question: string; answer?: PolicyAnswer; error?: string }

export function PolicyPage() {
  const { data: me } = useMe()
  const enabled = Boolean(me?.ai_enabled)
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [highlight, setHighlight] = useState<{ section: string; lines: number[] } | null>(null)
  const counter = useRef(0)
  const doc = useQuery({ queryKey: ['policy', 'document'], queryFn: () => get<PolicyDocument>('/api/ai/policy/document') })

  const ask = useMutation({
    mutationFn: (q: string) => post<PolicyAnswer>('/api/ai/policy/ask', { question: q }),
    onMutate: (q) => {
      const id = ++counter.current
      setTurns((t) => [{ id, question: q }, ...t])
      return { id }
    },
    onSuccess: (a, _q, ctx) => {
      setTurns((t) => t.map((x) => (x.id === ctx?.id ? { ...x, answer: a } : x)))
      setHighlight(a.section ? { section: a.section.id, lines: a.quotes.map((x) => x.line) } : null)
    },
    onError: (e, _q, ctx) => setTurns((t) => t.map((x) => (x.id === ctx?.id ? { ...x, error: e.message } : x))),
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const q = question.trim()
    if (q.length < 3 || ask.isPending) return
    ask.mutate(q)
    setQuestion('')
  }

  return (
    <>
      <PageHeader
        title="Policy assistant"
        description={
          doc.data
            ? `Answers come only from “${doc.data.title}”. Every answer shows the section and the exact lines it is based on. If the policy does not say, the answer is “I don't know”.`
            : 'Answers come only from the company policy document.'
        }
      />
      {!enabled && <div className="mb-5"><AiOffBanner /></div>}
      <div className="mb-5">
        <HowItWorks
          llm="Reads your question and the whole policy, writes the answer, and picks the section and line numbers it relied on."
          rules="Reading the PDF, splitting it into sections and numbering lines; checking that the cited section exists and every cited line belongs to it; quoting those lines word for word; replying exactly “I don't know” when the AI says the policy does not cover it or its citation fails the check."
        />
      </div>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="space-y-5">
          <Panel>
            <form onSubmit={submit}>
              <label htmlFor="question" className="text-sm font-medium">Your question</label>
              <Textarea
                id="question"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    submit(e)
                  }
                }}
                maxLength={500}
                rows={2}
                disabled={!enabled}
                placeholder={enabled ? 'For example: how much notice do I need to give?' : 'The assistant is off because no AI key is set.'}
                className="mt-1.5 bg-white"
              />
              <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap gap-2">
                  {EXAMPLES.map((ex) => (
                    <button key={ex} type="button" disabled={!enabled} onClick={() => setQuestion(ex)} className="rounded-full border px-3 py-1 text-xs text-muted-foreground hover:bg-accent hover:text-accent-foreground disabled:opacity-50">
                      {ex}
                    </button>
                  ))}
                </div>
                <Button type="submit" disabled={!enabled || question.trim().length < 3 || ask.isPending}>
                  {ask.isPending ? <Spinner /> : <Send />} Ask
                </Button>
              </div>
            </form>
          </Panel>

          {turns.length === 0 ? (
            <p className="px-1 text-sm text-muted-foreground">Answers appear here. They are not saved after you leave the page.</p>
          ) : (
            <ol className="space-y-4">
              {turns.map((t) => (
                <li key={t.id} className="rounded-xl border bg-card p-5">
                  <p className="text-sm font-medium text-rail">{t.question}</p>
                  {!t.answer && !t.error && <p className="mt-3 flex items-center gap-2 text-sm text-muted-foreground"><Spinner /> Reading the policy…</p>}
                  {t.error && <div className="mt-3"><FieldError message={t.error} /></div>}
                  {t.answer && <AnswerView a={t.answer} onShow={() => t.answer?.section && setHighlight({ section: t.answer.section.id, lines: t.answer.quotes.map((x) => x.line) })} />}
                </li>
              ))}
            </ol>
          )}
        </div>

        <Panel title={<span className="flex items-center gap-2"><BookOpenText className="size-4" /> The policy</span>} className="lg:sticky lg:top-6 lg:max-h-[calc(100dvh-3rem)] lg:overflow-y-auto">
          {doc.isLoading ? <Loading /> : doc.error ? <ErrorState error={doc.error} /> : <PolicyText doc={doc.data!} highlight={highlight} />}
        </Panel>
      </div>
    </>
  )
}

function AnswerView({ a, onShow }: { a: PolicyAnswer; onShow: () => void }) {
  if (!a.answerable) {
    return (
      <div className="mt-3">
        <p className="flex items-center gap-2 text-base font-semibold"><CircleHelp className="size-4 text-muted-foreground" /> {a.answer}</p>
        <p className="mt-1 text-sm text-muted-foreground">{a.reason}</p>
        {a.personal_hint && (
          <p className="mt-2 text-sm">
            Questions about your own balance or requests are answered on the <Link to="/leave" className="font-medium text-primary hover:underline">Leave page</Link>, not from the policy.
          </p>
        )}
      </div>
    )
  }
  return (
    <div className="mt-3 space-y-3">
      <p className="max-w-[70ch] text-[15px] leading-relaxed">{a.answer}</p>
      <figure className="rounded-lg bg-muted/70 p-3">
        <figcaption className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>Section {a.section!.id.slice(1)}: <span className="font-medium text-foreground">{a.section!.title}</span></span>
          <button onClick={onShow} className="text-primary hover:underline">Show in policy</button>
        </figcaption>
        <blockquote className="space-y-1 text-sm">
          {a.quotes.map((q) => (
            <p key={q.line} className="flex gap-2">
              <Quote className="mt-1 size-3 shrink-0 text-muted-foreground" aria-hidden />
              <span>{q.text} <span className="text-xs text-muted-foreground">(line {q.line}, page {q.page})</span></span>
            </p>
          ))}
        </blockquote>
      </figure>
      {a.cached && <p className="text-xs text-muted-foreground">Answered earlier; shown from the saved answer.</p>}
    </div>
  )
}

// PDF text comes as visual lines. Rejoin them into paragraphs: a line that ends a
// sentence and is clearly shorter than a full line closes its paragraph.
type Line = PolicyDocument['sections'][number]['lines'][number]
function paragraphs(lines: Line[]): Line[][] {
  const full = Math.max(...lines.map((l) => l.text.length), 1)
  const out: Line[][] = []
  let cur: Line[] = []
  for (const l of lines) {
    cur.push(l)
    if (/[.:)]$/.test(l.text) && l.text.length < full * 0.85) {
      out.push(cur)
      cur = []
    }
  }
  if (cur.length) out.push(cur)
  return out
}

function PolicyText({ doc, highlight }: { doc: PolicyDocument; highlight: { section: string; lines: number[] } | null }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!highlight) return
    ref.current?.querySelector(`[data-line="${highlight.lines[0]}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [highlight])
  return (
    <div ref={ref} className="space-y-4 text-sm">
      <p className="text-xs text-muted-foreground">{doc.filename}, {doc.pages} pages, {doc.sections.length} sections.</p>
      {doc.sections.map((s) => (
        <section key={s.id}>
          <h3 className={cn('font-semibold', highlight?.section === s.id ? 'text-primary' : 'text-rail')}>{s.id.slice(1)}. {s.title}</h3>
          <div className="mt-1 space-y-2 leading-relaxed text-foreground/85">
            {paragraphs(s.lines).map((para) => (
              <p key={para[0].line}>
                {para.map((l) => (
                  <span key={l.line} data-line={l.line} className={cn(highlight?.lines.includes(l.line) && 'rounded bg-leave-soft text-foreground ring-1 ring-leave/30')}>
                    {l.text}{' '}
                  </span>
                ))}
              </p>
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}
