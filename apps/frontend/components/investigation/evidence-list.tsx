'use client'

import { Check, Copy } from 'lucide-react'
import { useState } from 'react'

import { RunItYourself } from '@/components/investigation/run-it-yourself'
import type { EvidenceItem } from '@/lib/api'
import { cn } from '@/lib/utils'

const SHOWN = 10

function cell(value: unknown): string {
  if (value == null) return 'blank'
  if (typeof value === 'number') {
    return value.toLocaleString('en-US', { maximumFractionDigits: 2 })
  }
  return String(value)
}

/**
 * The queries behind the write-up, numbered the way the text refers to them. Those that were run and
 * then not used stand in a closed group at the end.
 */
export function EvidenceList({
  items,
  open,
  onToggle,
  datasetId,
}: {
  items: EvidenceItem[]
  open: Set<string>
  onToggle: (id: string, open: boolean) => void
  /** Set for someone who can open the dataset, to offer running a query again. */
  datasetId?: string
}) {
  const row = (e: EvidenceItem) => (
    <li key={e.id} id={`evidence-${e.id}`} className="scroll-mt-32 border-b border-ink/20">
      <details open={open.has(e.id)} onToggle={(ev) => onToggle(e.id, ev.currentTarget.open)}>
        <summary className="flex cursor-pointer flex-wrap items-baseline gap-x-4 gap-y-1 py-3 underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">
          <span className="tabular w-9 shrink-0 text-sm text-ink-mute">{e.id}</span>
          <span className="min-w-0 flex-1">{e.title}</span>
          {e.followup && <span className="w-full pl-[3.25rem] text-xs text-ink-mute sm:w-auto sm:pl-0">Asked by AI, answered by SQL</span>}
        </summary>
        {open.has(e.id) && <Body item={e} datasetId={datasetId} />}
      </details>
    </li>
  )
  const used = items.filter((e) => e.used !== false)
  const also = items.filter((e) => e.used === false)
  return (
    <>
      <ol className="border-t border-ink">{used.map(row)}</ol>
      {also.length > 0 && (
        <details className="mt-6">
          <summary className="w-fit cursor-pointer py-2.5 font-medium underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink">
            Also looked at, {also.length} {also.length === 1 ? 'query' : 'queries'}
          </summary>
          <p className="mb-4 mt-1 max-w-2xl leading-relaxed text-ink-mute">
            Run along the way. Nothing in the write-up rests on {also.length === 1 ? 'it' : 'them'}.
          </p>
          <ol className="border-t border-ink/40">{also.map(row)}</ol>
        </details>
      )}
    </>
  )
}

function Body({ item, datasetId }: { item: EvidenceItem; datasetId?: string }) {
  const [copied, setCopied] = useState<'no' | 'yes' | 'refused'>('no')
  async function copy() {
    try {
      await navigator.clipboard.writeText(item.sql ?? '')
      setCopied('yes')
    } catch {
      setCopied('refused')
    }
    setTimeout(() => setCopied('no'), 2500)
  }
  return (
    <div className={cn('grid gap-4 pb-6 md:pl-[3.25rem]', item.sql && 'lg:grid-cols-2')}>
      {item.sql && (
        <div className="min-w-0">
          <div className="relative">
            <pre
              tabIndex={0}
              aria-label={`SQL for ${item.id}`}
              className="max-h-80 overflow-auto border border-ink bg-ink p-4 pr-14 font-mono text-xs leading-relaxed text-paper focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
            >
              {item.sql}
            </pre>
            <button
              type="button"
              onClick={copy}
              aria-label="Copy the SQL"
              className="absolute right-1 top-1 grid h-10 w-10 place-items-center bg-ink text-paper hover:text-paper/70 focus-visible:outline focus-visible:outline-2 focus-visible:outline-paper"
            >
              {copied === 'yes' ? <Check className="h-4 w-4" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
            </button>
          </div>
          <span role="status" className={copied === 'refused' ? 'mt-2 block text-sm text-ink-mute' : 'sr-only'}>
            {copied === 'yes' ? 'Copied' : copied === 'refused' ? 'Your browser did not allow copying. Select the text instead.' : ''}
          </span>
          {datasetId && <div className="mt-3"><RunItYourself datasetId={datasetId} sql={item.sql} /></div>}
        </div>
      )}
      <div className="min-w-0 overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Result of {item.id}</caption>
          <thead>
            <tr className="border-b border-ink text-left">
              {item.columns.map((c) => (
                <th key={c} scope="col" className="whitespace-nowrap py-1.5 pr-4 text-xs font-medium text-ink-mute">{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {item.rows.slice(0, SHOWN).map((row, i) => (
              <tr key={i} className="border-b border-ink/10">
                {row.map((v, j) => (
                  <td key={j} className="tabular whitespace-nowrap py-1.5 pr-4">{cell(v)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {item.rows.length > SHOWN && (
          <p className="pt-2 text-xs text-ink-mute">First {SHOWN} of {item.rows.length} rows.</p>
        )}
      </div>
    </div>
  )
}
