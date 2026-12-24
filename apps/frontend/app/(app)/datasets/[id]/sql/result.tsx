'use client'

import { Download } from 'lucide-react'
import { useMemo, useState } from 'react'

import { ChartRenderer, coversOf, DataTable, suggestChart } from '@/components/charts'
import { AddToDashboard } from '@/components/chat/add-to-dashboard'
import { action } from '@/components/shared/action'
import { useWorkspace } from '@/hooks/use-workspace'
import type { DatasetDetail, SQLQueryResponse } from '@/lib/api'
import { downloadCsv } from './csv'

export function Result({ answer, sql, dataset }: { answer: SQLQueryResponse; sql: string; dataset: DatasetDetail }) {
  const { result_data: result, query_id, execution_ms: ms } = answer
  const { canEdit } = useWorkspace()
  const chart = useMemo(() => suggestChart(result), [result])
  const [drawn, setDrawn] = useState(false)
  const n = result.rows.length

  return (
    <section aria-labelledby="result" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-b border-ink pb-3">
        <div>
          <h2 id="result" className="heading-display text-2xl">
            {result.truncated && 'The first '}{n.toLocaleString('en-US')} {n === 1 ? 'row' : 'rows'}
          </h2>
          <p className="mt-1 text-sm text-ink-mute">
            {ms != null && `Took ${ms.toLocaleString('en-US')} ms.`}
            {result.truncated && ' There are more. Add a filter, or group them, to see the whole answer.'}
          </p>
        </div>
        {n > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            {chart && (
              <button type="button" aria-expanded={drawn} onClick={() => setDrawn(!drawn)} className={action('small', 'min-h-10')}>
                {drawn ? 'Hide the chart' : 'Draw a chart'}
              </button>
            )}
            <button type="button" onClick={() => downloadCsv(result, `${dataset.name} query`)} className={action('small', 'min-h-10')}>
              <Download className="h-4 w-4" aria-hidden /> Download CSV
            </button>
            {canEdit && <AddToDashboard queryId={query_id} />}
          </div>
        )}
      </div>
      {drawn && chart && <ChartRenderer chartType={chart.kind} chartConfig={chart.config} result={result} covers={coversOf(dataset, sql)} height={300} />}
      {n > 0
        ? <DataTable columns={result.columns} rows={result.rows} maxHeight={480} label="Query result" />
        : <p className="py-4 text-ink-mute">The query ran, and no rows matched it. Text in a WHERE has to match exactly, capitals included.</p>}
    </section>
  )
}
