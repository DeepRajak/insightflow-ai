import { Database, FileSpreadsheet, Globe, Store } from 'lucide-react'

import type { DatasetDetail, DatasetListItem, MetricItem } from '@/lib/api'

const FILE = { icon: FileSpreadsheet, connected: false }
const DATABASE = { icon: Database, connected: true }

const SOURCES: Record<string, { name: string; icon: typeof Database; connected: boolean }> = {
  csv: { name: 'CSV file', ...FILE },
  xlsx: { name: 'Excel file', ...FILE },
  xls: { name: 'Excel file', ...FILE },
  parquet: { name: 'Parquet file', ...FILE },
  postgres: { name: 'PostgreSQL', ...DATABASE },
  mysql: { name: 'MySQL', ...DATABASE },
  api: { name: 'Web address', icon: Globe, connected: true },
}

/** What a dataset comes from. A connected one can be read again, a file has to be uploaded again. */
export function sourceOf(d: Pick<DatasetListItem, 'source_type' | 'is_sample'>) {
  if (d.is_sample) return { name: 'Sample data', icon: Store, connected: false }
  return SOURCES[d.source_type] ?? { name: 'File', ...FILE }
}

/** "2026-12-23" becomes "23 Dec 2026". */
export function fullDate(day: string): string {
  return new Date(`${day.slice(0, 10)}T00:00:00Z`).toLocaleDateString('en-GB', {
    timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric',
  })
}

export const count = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString('en-US')} ${n === 1 ? one : many}`

/** There are figures to show. The time of a load is saved a little before its figures are. */
export const hasFigures = (d: DatasetDetail) => Boolean(d.last_refreshed && d.kpis)

/** "a", "a and b", "a, b and 3 more". */
export function named(names: string[], most = 3): string {
  const shown = names.slice(0, names.length === most + 1 ? names.length : most)
  const rest = names.length - shown.length
  const last = rest ? `${rest} more` : shown.pop()
  return shown.length ? `${shown.join(', ')} and ${last}` : last ?? ''
}

interface Column {
  name: string
  type?: string
  unique_count?: number | null
}

/** order_id, invoiceNo, uuid. A column with one of these names tells rows apart, it does not group them. */
const NUMBERED = /(?:^|[_\s-])(?:id|uuid|guid|key|no|nr|num|number|ref|reference)$|[a-z](?:Id|ID|No|Nr|Number)$/

/** Ways to split a figure into groups a person would compare: no dates, no order numbers, nothing nearly unique. */
export function splitsOf(data: Pick<DatasetDetail, 'metrics' | 'schema_info' | 'eda_report' | 'row_count'>): MetricItem[] {
  const known = new Map<string, Column>()
  for (const source of [data.schema_info, data.eda_report]) {
    for (const c of (source?.columns ?? []) as Column[]) known.set(c.name, { ...known.get(c.name), ...c })
  }
  return data.metrics.filter((m) => {
    if (m.kind !== 'dimension' || m.data_type === 'time') return false
    const column = known.get(m.expression.trim().replace(/^"(.*)"$/, '$1')) ?? known.get(m.name)
    if (column?.type === 'datetime') return false
    if ([m.name, column?.name ?? ''].some((name) => NUMBERED.test(name) || /^(ID|UUID|GUID)$/.test(name))) return false
    const groups = column?.unique_count ?? 0
    return groups <= Math.max(50, (data.row_count ?? Infinity) / 20)
  })
}

/** Where questions about this data are asked. */
export const askAbout = (id: string) => `/ask?dataset=${encodeURIComponent(id)}`

/** customer_type, as a person would write it: "Customer type". */
export function plainName(name: string): string {
  const text = name.replace(/_+/g, ' ').trim() || name
  return /^[a-z][a-z]/.test(text) ? text[0].toUpperCase() + text.slice(1) : text
}
