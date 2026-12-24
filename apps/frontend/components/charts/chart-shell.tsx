'use client'

import { useState, type ReactNode } from 'react'

import { action } from '@/components/shared/action'

interface Props {
  title?: string
  /** What is measured, by what. It stands in for axis titles. */
  heading: string
  note?: string | null
  legend?: ReactNode
  /** The same rows as a table, for anyone who would rather read them. */
  table: ReactNode
  children: ReactNode
}

/** What every chart has around it. The switch sits above the chart, so it stays put when pressed. */
export function ChartShell({ title, heading, note, legend, table, children }: Props) {
  const [asTable, setAsTable] = useState(false)
  return (
    <figure className="min-w-0">
      {title && <p className="mb-1 font-medium">{title}</p>}
      <div className="flex items-start justify-between gap-4">
        <figcaption className="pt-1.5 text-sm text-ink-mute">{heading}</figcaption>
        <button type="button" onClick={() => setAsTable((v) => !v)} className={action('quiet', '-my-1 min-h-10 shrink-0')}>
          {asTable ? 'Show as chart' : 'Show as table'}
        </button>
      </div>
      <div className="mt-2 space-y-3">
        {asTable ? table : <>{legend}{children}</>}
        {note && !asTable && <p className="text-sm text-ink-mute">{note}</p>}
      </div>
    </figure>
  )
}
