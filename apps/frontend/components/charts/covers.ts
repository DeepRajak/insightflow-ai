import type { DatasetDetail, Receipt } from '@/lib/api'
import type { Covers } from './types'

/**
 * The first and last day of the data a query read, so a chart can mark a month that is not whole.
 * The server puts them on the receipt of an AI answer, filters included. For SQL typed by hand they are
 * the dataset's own, and unknown when the query names no date column of it, or more than one.
 */
export function coversOf(dataset: DatasetDetail, sql: string, receipt?: Receipt | null): Covers {
  if (receipt?.covers) return [receipt.covers.first, receipt.covers.last]
  const columns = (dataset.eda_report?.columns ?? []) as Array<{ name: string; date_min?: string; date_max?: string }>
  const read = columns.filter((c) =>
    c.date_min && c.date_max && new RegExp(`(^|\\W)${c.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(\\W|$)`, 'i').test(sql))
  return read.length === 1 ? [read[0].date_min!.slice(0, 10), read[0].date_max!.slice(0, 10)] : null
}
