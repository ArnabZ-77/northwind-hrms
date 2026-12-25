import { AlertCircle, Inbox, Loader2, Sparkles } from 'lucide-react'
import type { ReactNode } from 'react'

import { ApiError } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'

export function Loading({ label = 'Loading', rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div role="status" aria-live="polite" className="space-y-2.5 py-2">
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-9 w-full bg-muted" style={{ opacity: 1 - i * 0.2 }} />
      ))}
    </div>
  )
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn('size-4 animate-spin', className)} aria-hidden />
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : 'Something went wrong.'
  const forbidden = error instanceof ApiError && error.status === 403
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg border border-absent/30 bg-absent-soft px-4 py-3 text-sm">
      <AlertCircle className="mt-0.5 size-4 shrink-0 text-absent" aria-hidden />
      <div className="flex-1">
        <p className="font-medium text-absent">{forbidden ? 'No access' : 'Could not load this'}</p>
        <p className="mt-0.5 text-foreground/80">{message}</p>
      </div>
      {onRetry && !forbidden && (
        <Button size="sm" variant="outline" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2 rounded-lg border border-dashed border-input px-5 py-6 text-sm">
      <Inbox className="size-5 text-muted-foreground" aria-hidden />
      <p className="font-medium">{title}</p>
      {children && <div className="text-muted-foreground">{children}</div>}
      {action}
    </div>
  )
}

export function AiOffBanner({ message }: { message?: string | null }) {
  return (
    <div role="status" className="flex items-start gap-3 rounded-lg border border-halfday/30 bg-halfday-soft px-4 py-3 text-sm">
      <Sparkles className="mt-0.5 size-4 shrink-0 text-halfday" aria-hidden />
      <div>
        <p className="font-medium text-halfday">{message ?? 'AI features are off: no API key set.'}</p>
        <p className="mt-0.5 text-foreground/80">
          Everything else in the portal works normally. To turn the AI on, set GEMINI_API_KEY (Google Gemini) or XAI_API_KEY (Grok) on the server and restart.
        </p>
      </div>
    </div>
  )
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight text-rail">{title}</h1>
        {description && <p className="mt-1 max-w-[70ch] text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}

export function Panel({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn('rounded-xl border bg-card p-5', className)}>
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-base font-semibold text-rail">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  )
}

export function FieldError({ message }: { message?: string | null }) {
  if (!message) return null
  return <p className="mt-1 text-sm text-absent">{message}</p>
}

/** Says plainly which part of an AI feature is the LLM and which is plain code (the brief asks for this). */
export function HowItWorks({ llm, rules }: { llm: string; rules: string }) {
  return (
    <details className="group rounded-lg border bg-card px-4 py-3 text-sm">
      <summary className="cursor-pointer font-medium text-rail">What the AI does here, and what plain rules do</summary>
      <dl className="mt-3 grid gap-3 sm:grid-cols-2">
        <div>
          <dt className="font-medium">LLM (Gemini or Grok)</dt>
          <dd className="mt-0.5 text-muted-foreground">{llm}</dd>
        </div>
        <div>
          <dt className="font-medium">Plain rules, no AI</dt>
          <dd className="mt-0.5 text-muted-foreground">{rules}</dd>
        </div>
      </dl>
    </details>
  )
}
