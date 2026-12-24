// The day strip: every leave request and preview drawn as a row of day cells,
// so "5 calendar days, 2 charged" is visible instead of something to trust.
// Charged days are filled (solid when approved, outlined while pending),
// weekends are hatched, holidays are violet.

import type { LeaveStatus } from '@/api/types'
import { fmtDay, isoDate, parseDate } from '@/lib/format'
import { cn } from '@/lib/utils'

const MAX_CELLS = 62

type CellKind = 'charged' | 'weekend' | 'holiday'

export function DayStrip({
  start,
  end,
  charged,
  holidays = {},
  status = 'PENDING',
  size = 'md',
  legend = false,
}: {
  start: string
  end: string
  charged: string[]
  holidays?: Record<string, string>
  status?: LeaveStatus | 'PREVIEW'
  size?: 'sm' | 'md'
  legend?: boolean
}) {
  const chargedSet = new Set(charged)
  const cells: { iso: string; date: Date; kind: CellKind; note: string }[] = []
  const d = parseDate(start)
  const last = parseDate(end)
  while (d <= last && cells.length < MAX_CELLS) {
    const iso = isoDate(d)
    const weekend = d.getDay() === 0 || d.getDay() === 6
    let kind: CellKind = 'charged'
    let note = 'charged'
    if (!chargedSet.has(iso)) {
      kind = weekend ? 'weekend' : 'holiday'
      note = weekend ? 'weekend, not charged' : `holiday${holidays[iso] ? `: ${holidays[iso]}` : ''}, not charged`
    }
    cells.push({ iso, date: new Date(d), kind, note })
    d.setDate(d.getDate() + 1)
  }
  const truncated = d <= last
  const muted = status === 'REJECTED' || status === 'CANCELLED'
  const solid = status === 'APPROVED'
  const box = size === 'sm' ? 'h-7 w-6 text-[10px]' : 'h-11 w-9 text-xs'

  return (
    <div>
      <ol className="flex flex-wrap gap-1" aria-label={`${cells.length} days, ${charged.length} charged`}>
        {cells.map((c) => (
          <li
            key={c.iso}
            title={`${fmtDay(c.iso)}: ${c.note}`}
            className={cn(
              'flex flex-col items-center justify-center rounded-md border leading-none tabular select-none',
              box,
              c.kind === 'charged' &&
                (solid
                  ? 'border-leave bg-leave text-white'
                  : 'border-leave border-dashed bg-leave-soft text-leave'),
              c.kind === 'weekend' && 'hatch border-transparent bg-weekend text-muted-foreground',
              c.kind === 'holiday' && 'border-holiday/30 bg-holiday-soft text-holiday',
              muted && 'opacity-45 saturate-0',
            )}
          >
            {size === 'md' && <span className="mb-1 font-medium opacity-80">{'SMTWTFS'[c.date.getDay()]}</span>}
            <span className="font-semibold">{c.date.getDate()}</span>
            <span className="sr-only">{c.note}</span>
          </li>
        ))}
        {truncated && <li className="self-center px-1 text-xs text-muted-foreground">…</li>}
      </ol>
      {legend && (
        <ul className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <li className="flex items-center gap-1.5">
            <span className="size-3 rounded-sm border border-dashed border-leave bg-leave-soft" /> Charged
          </li>
          <li className="flex items-center gap-1.5">
            <span className="hatch size-3 rounded-sm bg-weekend" /> Weekend
          </li>
          <li className="flex items-center gap-1.5">
            <span className="size-3 rounded-sm border border-holiday/30 bg-holiday-soft" /> Holiday
          </li>
        </ul>
      )}
    </div>
  )
}

const STATUS_STYLE: Record<LeaveStatus, string> = {
  PENDING: 'border-halfday/40 bg-halfday-soft text-halfday',
  APPROVED: 'border-present/30 bg-present-soft text-present',
  REJECTED: 'border-absent/30 bg-absent-soft text-absent',
  CANCELLED: 'border-border bg-muted text-muted-foreground',
}

export function StatusPill({ status }: { status: LeaveStatus }) {
  return (
    <span className={cn('inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium', STATUS_STYLE[status])}>
      {status.charAt(0) + status.slice(1).toLowerCase()}
    </span>
  )
}
