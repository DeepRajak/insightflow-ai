'use client'

/**
 * Rows as a table that can be sorted and paged. Import it from this file, not from the barrel:
 * pages that only need a table must not load anything about charts.
 */
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from 'lucide-react'
import { useMemo, useRef, useState, type ReactNode } from 'react'

import { cn } from '@/lib/utils'
import { isCode, plainDate } from './shared-styles'

interface Props {
  rows: unknown[][]
  columns: string[]
  pageSize?: number
  /** Height in px before the table scrolls inside itself. */
  maxHeight?: number
  /** What the table holds, for people who cannot see it. */
  label?: string
  className?: string
}

interface Column {
  name: string
  numeric: boolean
  show: (v: unknown) => string
}

type Sort = { column: number; down: boolean } | null

const text = (v: unknown) => (typeof v === 'object' && v !== null ? JSON.stringify(v) : plainDate(String(v)))

/** Digits a column needs after the point, up to two. Rounding noise such as 0.30000000000000004 does not count. */
function places(values: number[]): number {
  const need = values.map((v) => (Math.abs(v) < 1 ? '' : String(+v.toPrecision(12)).split('.')[1] ?? '').length)
  return Math.min(2, Math.max(0, ...need))
}

function describe(name: string, values: unknown[]): Column {
  const present = values.filter((v) => v != null)
  if (!present.length || !present.every((v) => typeof v === 'number')) return { name, numeric: false, show: text }
  if (isCode(name, present)) return { name, numeric: true, show: String }
  const digits = places(present as number[])
  const whole = new Intl.NumberFormat('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
  const small = new Intl.NumberFormat('en-US', { maximumSignificantDigits: 4 })
  return {
    name,
    numeric: true,
    show: (v) => (v !== 0 && Math.abs(v as number) < 1 ? small : whole).format(v as number),
  }
}

/** Blanks go last whichever way the column is sorted. */
function compare(a: unknown, b: unknown, down: boolean): number {
  if (a == null || b == null) return a == null ? (b == null ? 0 : 1) : -1
  const order = typeof a === 'number' && typeof b === 'number' ? a - b : text(a).localeCompare(text(b), 'en', { numeric: true })
  return down ? -order : order
}

export function DataTable({ rows, columns, pageSize = 25, maxHeight = 480, label = 'Table', className }: Props) {
  const [sort, setSort] = useState<Sort>(null)
  const [wanted, setWanted] = useState(0)
  const box = useRef<HTMLDivElement>(null)

  const described = useMemo(() => columns.map((c, i) => describe(c, rows.map((r) => r[i]))), [rows, columns])
  const sorted = useMemo(
    () => (sort ? [...rows].sort((a, b) => compare(a[sort.column], b[sort.column], sort.down)) : rows),
    [rows, sort],
  )

  const pages = Math.max(1, Math.ceil(rows.length / pageSize))
  const page = Math.min(wanted, pages - 1)
  const from = page * pageSize
  const shown = sorted.slice(from, from + pageSize)

  /** Every page is read from its first row, also when the last one was scrolled to its end. */
  function setPage(to: number) {
    setWanted(to)
    if (box.current) box.current.scrollTop = 0
  }

  /** Largest first for figures, A to Z for names, then the other way, then as it came. */
  function sortBy(column: number) {
    const first = described[column].numeric
    setSort((s) => (s?.column !== column ? { column, down: first } : s.down === first ? { column, down: !first } : null))
    setPage(0)
  }

  return (
    <div className={cn('min-w-0', className)}>
      <div
        ref={box}
        role="region"
        aria-label={label}
        tabIndex={0}
        className="overflow-auto border border-ink/20 bg-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
        style={{ maxHeight }}
      >
        <table className="w-full border-collapse whitespace-nowrap text-sm">
          <thead>
            <tr>
              {described.map((c, i) => {
                const on = sort?.column === i
                const Arrow = sort?.down ? ArrowDown : ArrowUp
                return (
                  <th
                    key={i}
                    scope="col"
                    aria-sort={on ? (sort.down ? 'descending' : 'ascending') : undefined}
                    className="sticky top-0 z-10 bg-secondary p-0 font-normal shadow-[inset_0_-1px_0_rgba(10,10,10,0.25)]"
                  >
                    <button
                      type="button"
                      onClick={() => sortBy(i)}
                      className={cn(
                        'flex min-h-10 w-full items-center gap-1 px-3 text-ink-mute hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink',
                        c.numeric && 'flex-row-reverse',
                        on && 'font-medium text-ink',
                      )}
                    >
                      {c.name}
                      <Arrow className={cn('h-3.5 w-3.5 shrink-0', !on && 'invisible')} aria-hidden />
                    </button>
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {shown.map((row, r) => (
              <tr key={from + r} className="border-b border-ink/10 last:border-0 hover:bg-secondary/60">
                {described.map((c, i) => {
                  const value = row[i]
                  if (value == null) {
                    return (
                      <td key={i} className={cn('px-3 py-2 text-ink-mute', c.numeric && 'text-right')}>
                        <span aria-hidden>–</span><span className="sr-only">blank</span>
                      </td>
                    )
                  }
                  const show = c.show(value)
                  return (
                    <td
                      key={i}
                      title={show.length > 40 || (c.numeric && Number(show.replace(/,/g, '')) !== value) ? String(value) : undefined}
                      className={cn('max-w-80 truncate px-3 py-2', c.numeric && 'tabular text-right', show.length > 40 && 'min-w-60 whitespace-normal')}
                    >
                      {show.length > 40 ? <span className="line-clamp-3 break-words">{show}</span> : show}
                    </td>
                  )
                })}
              </tr>
            ))}
            {rows.length === 0 && (
              <tr>
                <td colSpan={Math.max(1, columns.length)} className="px-3 py-12 text-center text-ink-mute">No rows</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {pages > 1 && (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm text-ink-mute">
          <span aria-live="polite" className="tabular">
            Rows {(from + 1).toLocaleString('en-US')} to {(from + shown.length).toLocaleString('en-US')} of {rows.length.toLocaleString('en-US')}
          </span>
          <div className="flex gap-1">
            <Turn label="First page" disabled={page === 0} onClick={() => setPage(0)}><ChevronsLeft className="h-4 w-4" aria-hidden /></Turn>
            <Turn label="Previous page" disabled={page === 0} onClick={() => setPage(page - 1)}><ChevronLeft className="h-4 w-4" aria-hidden /></Turn>
            <Turn label="Next page" disabled={page === pages - 1} onClick={() => setPage(page + 1)}><ChevronRight className="h-4 w-4" aria-hidden /></Turn>
            <Turn label="Last page" disabled={page === pages - 1} onClick={() => setPage(pages - 1)}><ChevronsRight className="h-4 w-4" aria-hidden /></Turn>
          </div>
        </div>
      )}
    </div>
  )
}

/** Stays focusable at the ends, so a keyboard user who reaches the last page keeps their place. */
function Turn({ label, disabled, onClick, children }: { label: string; disabled: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-disabled={disabled}
      onClick={disabled ? undefined : onClick}
      className="grid h-10 w-10 place-items-center border border-ink/30 bg-paper-card text-ink hover:bg-ink hover:text-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink aria-disabled:cursor-default aria-disabled:border-ink/10 aria-disabled:bg-transparent aria-disabled:text-ink-mute/60"
    >
      {children}
    </button>
  )
}
