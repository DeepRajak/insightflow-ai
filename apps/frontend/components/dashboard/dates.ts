import type { BoardContent } from './types'
import { parseTime } from '@/lib/utils'

const PLAIN = /^\d{4}-\d\d-\d\d$/

/** "14 Dec", with the year when it is not this one. */
function day(iso: string, long = false): string {
  const plain = PLAIN.test(iso)
  const date = plain ? new Date(`${iso}T00:00:00Z`) : parseTime(iso)
  const year = plain ? date.getUTCFullYear() : date.getFullYear()
  return date.toLocaleDateString('en-GB', {
    day: 'numeric',
    month: long ? 'long' : 'short',
    year: long || year !== new Date().getFullYear() ? 'numeric' : undefined,
    timeZone: plain ? 'UTC' : undefined,
  })
}

/** A plain date is the last day in the data. A full time only says when the data was loaded. */
export function dataDate(asOf: string, long = false): string {
  return PLAIN.test(asOf) ? `Data to ${day(asOf, long)}` : `Data loaded ${day(asOf, long)}`
}

/** The date of one widget, or nothing when the page has said it already. */
export const ownDate = (asOf: string | null | undefined, pageDate: string | null) =>
  asOf && !(pageDate && dataDate(asOf) === dataDate(pageDate)) ? dataDate(asOf) : null

export const longDay = (iso: string) => day(iso, true)

/** The oldest date of anything on the board, so it never claims to be fresher than its oldest part. */
export function oldestDate({ charts, figures }: Pick<BoardContent, 'charts' | 'figures'>): string | null {
  const all = [...charts.values(), ...Object.values(figures)].flatMap((w) => (w?.as_of ? [w.as_of] : []))
  const plain = all.filter((d) => PLAIN.test(d))
  const sorted = (plain.length ? plain : all).sort((a, b) => parseTime(a).getTime() - parseTime(b).getTime())
  return sorted[0] ?? null
}
