'use client'

import { useState } from 'react'

import { FIELD } from '@/components/shared/field'
import type { DatasetDetail } from '@/lib/api'
import { cn } from '@/lib/utils'

const KIND: Record<string, string> = { numeric: 'number', datetime: 'date', boolean: 'yes or no', categorical: 'text' }
const RESERVED = /^(select|from|where|group|order|by|limit|offset|join|on|as|and|or|not|in|is|null|like|case|when|then|else|end|union|all|having|desc|asc|table|column|user|default|primary|foreign|check|unique|references)$/i

/** A name with spaces, capitals or a meaning of its own has to be quoted. */
export const quoted = (name: string) => (/^[a-z_][a-z0-9_]*$/.test(name) && !RESERVED.test(name) ? name : `"${name.replace(/"/g, '""')}"`)

export function ColumnList({ dataset, onPick }: { dataset: DatasetDetail; onPick: (name: string) => void }) {
  const [find, setFind] = useState('')
  const columns = (dataset.schema_info?.columns ?? []) as Array<{ name: string; type: string }>
  const shown = columns.filter((c) => c.name.toLowerCase().includes(find.trim().toLowerCase()))
  if (!columns.length) return null
  return (
    <section aria-labelledby="columns">
      <h2 id="columns" className="font-medium">Columns</h2>
      <p className="text-sm text-ink-mute">Press one to put it in the query.</p>
      {columns.length > 12 && (
        <label className="mt-2 block text-sm">
          Find a column
          <input value={find} onChange={(e) => setFind(e.target.value)} className={cn(FIELD, 'py-2')} />
        </label>
      )}
      <ul className={cn('mt-2 border-y border-ink/20', columns.length > 12 && 'max-h-72 overflow-y-auto lg:max-h-96')}>
        {shown.map((c) => (
          <li key={c.name} className="border-b border-ink/10 last:border-0">
            <button
              type="button"
              onClick={() => onPick(quoted(c.name))}
              className="flex min-h-10 w-full items-center justify-between gap-3 px-1 text-left text-sm hover:bg-ink hover:text-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink"
            >
              <span className="min-w-0 truncate font-mono" title={c.name}>{c.name}</span>
              <span className="shrink-0 text-xs opacity-70">{KIND[c.type] ?? c.type}</span>
            </button>
          </li>
        ))}
        {!shown.length && <li className="py-3 text-sm text-ink-mute">No column has that in its name.</li>}
      </ul>
    </section>
  )
}
