import { genId, type Widget, type WidgetSize } from './types'
import { useDataset } from '@/hooks/use-datasets'
import { useQueryHistory } from '@/hooks/use-queries'
import type { DatasetDetail, QueryHistoryItem } from '@/lib/api'

const MOST_ANSWERS = 4

/** Answers to questions, newest first. SQL somebody tried out goes on a board from the SQL page itself. */
export const recentAnswers = (history: QueryHistoryItem[]) => history.filter((q) => q.generated_sql && q.type === 'ai')

export const answerTitle = (q: QueryHistoryItem) =>
  (typeof q.chart_config?.title === 'string' && q.chart_config.title) || q.input_text || 'A question'

/** The latest charts, each title once. */
function startingAnswers(history: QueryHistoryItem[]): QueryHistoryItem[] {
  const titles = new Set<string>()
  return recentAnswers(history)
    .filter((q) => q.chart_config && q.chart_config.chart_type !== 'table')
    .filter((q) => !titles.has(answerTitle(q)) && titles.add(answerTitle(q)))
    .slice(0, MOST_ANSWERS)
}

interface Starter {
  widgets: Widget[]
  /** What it puts on the board, in words. */
  text: string
}

/** A first board made of what the dataset already knows: its main measures, their trend, and past answers. */
function starterFor(dataset: DatasetDetail, history: QueryHistoryItem[]): Starter {
  const measures = (dataset.pulse?.metrics ?? []).slice(0, 4)
  const answers = startingAnswers(history)
  const figure = (m: (typeof measures)[number], view: 'number' | 'trend', size: WidgetSize): Widget => ({
    id: genId(), type: 'kpi_card', size, config: { dataset_id: dataset.id, measure: m.key, label: m.label, view },
  })
  // The first measure gets the trend, which has its number beside it. The others are numbers.
  const [first, ...others] = measures
  const widgets: Widget[] = [
    ...(first ? [figure(first, 'trend', 12)] : []),
    ...others.map((m) => figure(m, 'number', others.length > 2 ? 4 : 6)),
    ...answers.map((q): Widget => ({ id: genId(), type: 'chart', size: 6, query_id: q.id })),
  ]
  const parts = [
    first && `the ${first.label} trend`,
    ...others.map((m) => m.label),
    answers.length > 0 && `${answers.length} ${answers.length === 1 ? 'answer' : 'answers'} you already have`,
  ].filter(Boolean)
  const nothing =
    dataset.pulse?.reason === 'no_dates'
      ? 'This dataset has no dates, so there are no figures to follow yet. The dashboard starts empty.'
      : 'There are no figures or answers for this dataset yet. The dashboard starts empty.'
  const list = parts.length > 1 ? `${parts.slice(0, -1).join(', ')}, and ${parts.at(-1)}` : parts[0]
  return { widgets, text: list ? `Starts with ${list}. You can change all of it.` : nothing }
}

export function useStarter(datasetId: string) {
  const dataset = useDataset(datasetId || null)
  const history = useQueryHistory(datasetId || null)
  return {
    starter: dataset.data && history.data ? starterFor(dataset.data, history.data) : null,
    isError: dataset.isError || history.isError,
    retry: () => {
      void dataset.refetch()
      void history.refetch()
    },
  }
}
