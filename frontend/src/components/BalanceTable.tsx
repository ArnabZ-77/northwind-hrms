import { Info } from 'lucide-react'

import type { Balance } from '@/api/types'
import { LEAVE_LABEL, parseDate } from '@/lib/format'
import { cn } from '@/lib/utils'

export function BalanceTable({ balances, today, compact = false }: { balances: Balance[]; today: string; compact?: boolean }) {
  const year = balances[0]?.year
  const t = parseDate(today)
  const isCurrentYear = year === t.getFullYear()
  return (
    <div>
      <table className="w-full text-sm tabular">
        <caption className="sr-only">Leave balance for {year}</caption>
        <thead>
          <tr className="text-left text-xs text-muted-foreground">
            <th className="pb-2 font-medium">{year}</th>
            <th className="pb-2 text-right font-medium">Credited</th>
            <th className="pb-2 text-right font-medium">Used</th>
            <th className="pb-2 text-right font-medium">Pending</th>
            <th className="pb-2 text-right font-medium">Available</th>
          </tr>
        </thead>
        <tbody>
          {balances.map((b) => (
            <tr key={b.type} className="border-t">
              <th scope="row" className={cn('text-left font-medium', compact ? 'py-2' : 'py-3')}>
                {LEAVE_LABEL[b.type]}
              </th>
              <td className="text-right">{b.credited}</td>
              <td className="text-right">{b.used}</td>
              <td className="text-right">{b.pending}</td>
              <td className={cn('text-right text-base font-semibold', b.available > 0 ? 'text-leave' : 'text-muted-foreground')}>
                {b.available}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {isCurrentYear && t.getMonth() === 0 && (
        <p className="mt-3 flex gap-2 rounded-md bg-accent px-3 py-2 text-xs text-accent-foreground">
          <Info className="mt-px size-3.5 shrink-0" aria-hidden />
          It is January, so only 1 casual day has been credited so far this year. Casual leave starts again from zero on
          1 January (unused days do not carry over) and grows by 1 on the 1st of each month. All 8 sick days are credited
          on 1 January.
        </p>
      )}
    </div>
  )
}
