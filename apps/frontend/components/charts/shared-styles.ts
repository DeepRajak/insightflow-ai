/** How charts and tables write numbers, dates and column names. No chart library in here. */
import { formatMeasure } from '@/lib/utils'

/** "change_pct" holds percentages. The AI is told to name them that way. */
export const isPercent = (column: string) => /(^|_)(pct|percent|percentage)$|%$/i.test(column)

/** Years, ids and codes are names made of digits, so they get no thousands separators. */
const CODE = /(^|[_ ])(year|id|ids|key|code|zip|postcode|phone|sku|no)$/i
export const isCodeName = (column: string) => CODE.test(column)
export function isCode(column: string, values: unknown[]): boolean {
  if (isCodeName(column)) return true
  const present = values.filter((v) => v != null)
  return present.length > 0 && present.every((v) => Number.isInteger(v) && (v as number) >= 1900 && (v as number) <= 2100)
}

/** "total_revenue" becomes "Total revenue". An expression such as SUM(x * 0.2) is left alone. */
export function columnName(column: string): string {
  if (!/^\w+$/.test(column)) return column
  const words = column.replace(/_(pct|percent|percentage)$/i, '').replace(/_+/g, ' ').trim() || column
  return words[0].toUpperCase() + words.slice(1)
}

/** The figure in full, the way the rest of the site writes it. */
export function fullNumber(value: unknown, column = ''): string {
  if (value == null) return 'blank'
  if (typeof value !== 'number') return String(value)
  const unit = isPercent(column) ? '%' : ''
  if (value !== 0 && Math.abs(value) < 0.01) return `${value.toLocaleString('en-US', { maximumSignificantDigits: 3 })}${unit}`
  return unit ? `${value.toLocaleString('en-US', { maximumFractionDigits: 2 })}%` : formatMeasure(value)
}

/** Axis figures, in one style per axis: 0, 2,000, 4,000 or 0, 20K, 40K. */
export function tickNumbers(values: Array<number | null>, column = ''): (v: unknown) => string {
  const short = values.some((v) => v != null && Math.abs(v) >= 10_000)
  const format = new Intl.NumberFormat('en-US', short
    ? { notation: 'compact', maximumFractionDigits: 2 }
    : { maximumSignificantDigits: 4 })
  const unit = isPercent(column) ? '%' : ''
  return (v) => (typeof v === 'number' ? `${format.format(v)}${unit}` : String(v))
}

const DATE = /^(\d{4})-(\d\d)(?:-(\d\d)(?:[T ](\d\d):(\d\d)(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?)?)?$/

/** "2026-03", "2026-03-14" or "2026-03-14T09:00:00" as milliseconds, else null. No time zone moves it. */
export function dateValue(v: unknown): number | null {
  const d = typeof v === 'string' ? DATE.exec(v) : null
  // Order numbers such as 1001-44 look like a year and a month too.
  if (!d || +d[2] < 1 || +d[2] > 12 || +(d[3] ?? 1) > 31) return null
  return Date.UTC(+d[1], +d[2] - 1, +(d[3] ?? 1), +(d[4] ?? 0), +(d[5] ?? 0))
}

/** A date as a table shows it: "2026-03-14", with the time only when there is one. */
export const plainDate = (text: string) =>
  DATE.test(text) ? text.replace(/[T ]00:00(:00(\.0+)?)?(Z|\+00:?00)?$/, '').replace('T', ' ') : text

export interface Labels {
  /** For an axis, where room is short. */
  short: (v: unknown) => string
  /** For a tooltip or a sentence. */
  full: (v: unknown) => string
}

/**
 * Labels for one axis. They depend on the whole set, because the first of every month means months,
 * and dates over more than one year need the year.
 */
export function labelsFor(values: unknown[]): Labels {
  const dates = values.map(dateValue)
  if (!values.length || dates.some((d) => d == null)) {
    const full = (v: unknown) => (v == null || v === '' ? 'Blank' : String(v))
    return {
      full,
      short: (v) => {
        const text = full(v)
        return text.length > 18 ? `${text.slice(0, 17).trimEnd()}…` : text
      },
    }
  }
  const at = dates.map((d) => new Date(d as number))
  const timed = at.some((d) => d.getUTCHours() || d.getUTCMinutes())
  const months = !timed && (at.length > 1 || String(values[0]).length === 7) && at.every((d) => d.getUTCDate() === 1)
  const yearly = months && at.length > 1 && at.every((d) => d.getUTCMonth() === 0)
  const years = new Set(at.map((d) => d.getUTCFullYear())).size > 1
  const write = (options: Intl.DateTimeFormatOptions) => {
    const format = new Intl.DateTimeFormat('en-GB', { ...options, timeZone: 'UTC' })
    // Labels also arrive as milliseconds, from an axis that is a real time scale.
    return (v: unknown) => {
      const ms = typeof v === 'number' ? v : dateValue(v)
      return ms == null ? String(v ?? 'Blank') : format.format(ms)
    }
  }
  if (yearly) return { short: write({ year: 'numeric' }), full: write({ year: 'numeric' }) }
  if (months) {
    return {
      short: write({ month: 'short', year: years ? 'numeric' : undefined }),
      full: write({ month: 'long', year: 'numeric' }),
    }
  }
  const time: Intl.DateTimeFormatOptions = timed ? { hour: '2-digit', minute: '2-digit' } : {}
  return {
    short: write({ day: 'numeric', month: 'short', year: years ? 'numeric' : undefined, ...time }),
    full: write({ day: 'numeric', month: 'short', year: 'numeric', ...time }),
  }
}
