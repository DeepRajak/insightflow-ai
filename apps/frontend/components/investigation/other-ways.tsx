import type { ReactNode } from 'react'

import { Bar } from '@/components/investigation/contribution-chart'
import { waysSentence, type Ways } from '@/components/investigation/ways'
import type { Alternatives, OtherWay } from '@/lib/api'
import { cn, formatChange } from '@/lib/utils'

/** The same change, worked out in every other fair way. One row for each, and one for the way used above. */
export function OtherWays({ found, choices, subject, note, receipt }: {
  found: Ways
  choices: Alternatives['choices']
  subject: string | null
  /** What the answers depend on most, when they do not agree. */
  note?: string
  /** The button that opens the query behind a row. */
  receipt: (id: string) => ReactNode
}) {
  const rows = [...(found.main ? [found.main] : []), ...found.others]
  const from = Math.min(0, ...rows.map((w) => w.change_pct))
  const range = Math.max(0, ...rows.map((w) => w.change_pct)) - from || 1
  const describe = (w: OtherWay) =>
    [
      choices.baseline[w.baseline],
      w.records !== 'all' && choices.records[w.records]?.toLowerCase(),
      w.basis !== 'total' && choices.basis[w.basis]?.toLowerCase(),
    ].filter(Boolean).join(', ')

  return (
    <>
      <p className="mt-1 leading-relaxed">{waysSentence(found, subject)}{note && ` ${note}`}</p>
      <p className="mt-1 max-w-2xl leading-relaxed text-ink-mute">
        Someone else could fairly compare with another stretch of time, or leave some records out. Each row is one such
        choice. Those that come down to the same calculation are left out.
      </p>
      <table className="mt-4 w-full table-fixed text-sm">
        <caption className="sr-only">The change, worked out each way</caption>
        <thead>
          <tr className="border-b border-ink/25 text-left text-xs text-ink-mute">
            <th scope="col" className="py-2 pr-3 font-normal sm:w-[42%]">Compared with</th>
            <th scope="col" className="hidden py-2 font-normal sm:table-cell"><span className="sr-only">Bar</span></th>
            <th scope="col" className="w-[4.5rem] py-2 text-right font-normal">Change</th>
            <th scope="col" className="w-14 py-2 text-right font-normal"><span className="sr-only">Read from</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((w, i) => {
            const main = w === found.main
            return (
              <tr key={i} className="border-b border-ink/10">
                <th scope="row" className={cn('py-3 pr-3 text-left font-normal leading-snug', main && 'font-semibold')}>
                  {describe(w)}{main && ', as in the finding'}
                </th>
                <td className="hidden sm:table-cell"><Bar value={w.change_pct} red={main} zero={(-from / range) * 100} range={range} /></td>
                <td className={cn('tabular py-3 text-right', main && 'font-semibold')}>{formatChange(w.change_pct)}</td>
                <td className="py-3 text-right">{receipt(w.evidence)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </>
  )
}
