import type { ResultData } from '@/components/charts'

function cell(value: unknown): string {
  if (value == null) return ''
  if (typeof value === 'number') return String(value)
  let text = typeof value === 'object' ? JSON.stringify(value) : String(value)
  // A spreadsheet runs text that starts like this as a formula.
  if (/^[=+\-@\t\r\n＝＋－＠]/.test(text)) text = `'${text}`
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

const toCsv = ({ columns, rows }: ResultData) => [columns, ...rows].map((r) => r.map(cell).join(',')).join('\r\n')

export function downloadCsv(result: ResultData, name: string) {
  // The mark at the start tells Excel that this is UTF-8.
  const url = URL.createObjectURL(new Blob(['\ufeff', toCsv(result)], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${name.replace(/[\\/:*?"<>|]+/g, ' ').trim() || 'query'}.csv`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
