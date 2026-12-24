'use client'

import { useMutation } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useState } from 'react'

import { ChartRenderer, coversOf, type ChartConfig } from '@/components/charts'
import { action } from '@/components/shared/action'
import { problemText } from '@/hooks/use-datasets'
import { useStartInvestigation } from '@/hooks/use-investigations'
import { useQueryHistory } from '@/hooks/use-queries'
import { useWorkspace } from '@/hooks/use-workspace'
import { api, type DatasetDetail } from '@/lib/api'
import { cn, formatMeasure } from '@/lib/utils'
import { AddToDashboard } from './add-to-dashboard'
import { Receipt } from './receipt'
import { SuggestedQuestions } from './suggested-questions'
import type { Turn } from './types'

interface Props {
  turn: Turn & { answer: NonNullable<Turn['answer']> }
  dataset: DatasetDetail
  /** Given for the newest answer only: that is the one a follow-up would follow. */
  onAsk?: (question: string) => void
  busy?: boolean
}

/** The answer, when it is one number. Only as the sentence writes it, so the two can never differ. */
function theFigure({ result_data: { columns, rows }, insight }: Props['turn']['answer']): string | null {
  const value = rows.length === 1 && columns.length === 1 ? rows[0][0] : null
  if (typeof value !== 'number') return null
  const text = formatMeasure(Math.abs(value))
  const said = new RegExp(`(?:^|[^\\d.,])([-−]?[$€£¥₹]?${text.replace('.', '\\.')}%?)(?!\\d|[.,]\\d)`).exec(insight ?? '')
  return said ? said[1] : null
}

export function AssistantMessage({ turn, dataset, onAsk, busy }: Props) {
  const { answer, question } = turn
  const datasetId = dataset.id
  const { canEdit } = useWorkspace()
  const investigate = useStartInvestigation()
  // Someone may have checked it after it was asked, here or on another page.
  const history = useQueryHistory(datasetId)
  const now = history.data?.find((q) => q.id === answer.query_id)
  const canAdd = canEdit && Boolean(answer.sql) && answer.evidence?.grade !== 'unanswered'
  // The sentence may arrive after the chart. Its room is kept, so the chart does not jump.
  const [keepRoom] = useState(turn.state === 'writing')
  const fetched = useMutation({ mutationFn: () => api.queries.sql({ dataset_id: datasetId, sql: answer.sql }) })
  const result = fetched.data?.result_data ?? answer.result_data
  // One figure is already in the sentence, so a chart of it would say nothing.
  const worthDrawing = result.rows.length > 1 || (result.rows.length === 1 && result.columns.length > 2)
  const figure = theFigure(answer)

  return (
    <div className="space-y-5 border border-ink/25 bg-paper-card p-5 sm:p-7">
      {figure && <p className="tabular text-5xl font-semibold">{figure}</p>}
      <div className={cn(keepRoom && 'min-h-[5.25rem]', figure && '!mt-3')}>
        {turn.state === 'writing' ? (
          <p className="text-xl text-ink-mute motion-safe:animate-pulse sm:text-2xl">Writing it up</p>
        ) : (
          <p className="max-w-3xl whitespace-pre-line break-words text-xl leading-snug sm:text-2xl sm:leading-snug">{answer.insight || 'The query ran. Its result is below.'}</p>
        )}
      </div>

      {worthDrawing && (
        <ChartRenderer chartType={answer.chart_type} chartConfig={answer.chart_config as ChartConfig} result={result} covers={coversOf(dataset, answer.sql, answer.evidence)} height={300} bare />
      )}
      {answer.result_data.left_out && !fetched.data && (
        <p className="flex flex-wrap items-center gap-x-4 text-sm text-ink-mute">
          {fetched.isError ? problemText(fetched.error, 'The rows did not load.') : 'The rows behind this are not kept.'}
          <button type="button" onClick={() => fetched.mutate()} disabled={fetched.isPending} className={action('small', 'min-h-10')}>
            {fetched.isPending ? 'Running…' : 'Run the query again'}
          </button>
        </p>
      )}

      {turn.state !== 'writing' && (
        <Receipt answer={answer} datasetId={datasetId} verified={now ? Boolean(now.verified_at) : answer.is_verified} />
      )}

      {turn.state !== 'writing' && (answer.suggest_investigation || canAdd) && (
        <div className="flex flex-wrap items-center gap-3">
          {answer.suggest_investigation && (
            <button
              type="button"
              disabled={investigate.isPending}
              onClick={() => investigate.mutate({ dataset_id: datasetId, question })}
              className={action('secondary')}
            >
              <Search className="h-4 w-4" aria-hidden /> {investigate.isPending ? 'Starting…' : 'Investigate this change'}
            </button>
          )}
          {canAdd && <AddToDashboard queryId={answer.query_id} />}
        </div>
      )}

      {onAsk && turn.state !== 'writing' && answer.followups.length > 0 && (
        <div className="border-t border-ink/20 pt-4">
          <p className="mb-2.5 text-sm font-medium">You could ask next</p>
          <SuggestedQuestions questions={answer.followups} onPick={onAsk} disabled={busy} />
        </div>
      )}
    </div>
  )
}
