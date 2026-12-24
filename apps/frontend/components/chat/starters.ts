import { splitsOf } from '@/components/datasets/facts'
import type { DatasetDetail } from '@/lib/api'

interface Column {
  name: string
  null_pct?: number | null
  unique_count?: number | null
}

/** Names that point at a person, or hold text instead of groups. */
const NOT_A_GROUP =
  /(^|[_ ])(code|sku|name|email|mail|phone|mobile|address|street|zip|postcode|url|ip|user|password|token|notes?|comments?|description|title)$/i

const words = (name: string) => name.replace(/_/g, ' ').toLowerCase()

/**
 * First questions, made from what this dataset holds. They name columns and measures but never quote
 * a value, because a value may come from a private column.
 */
export function starterQuestions(dataset: DatasetDetail): string[] {
  const columns = (dataset.eda_report?.columns ?? []) as Column[]
  const about = new Map(columns.map((c) => [c.name, c]))
  const groups = splitsOf(dataset)
    .filter((m) => !NOT_A_GROUP.test(m.name))
    .filter((m) => { const n = about.get(m.name)?.unique_count; return n == null || (n > 1 && n <= 40) })
    .map((m) => words(m.name))
  const [by, other] = groups

  const pulse = dataset.pulse
  const moving = pulse?.metrics.find((m) => Math.abs(m.change_pct ?? 0) >= 3)
  const main = pulse?.metrics[0]?.label ?? dataset.metrics.find((m) => m.kind === 'measure')?.name
  const measure = main ? words(main) : null
  const gap = columns.find((c) => (c.null_pct ?? 0) >= 5 && (c.null_pct ?? 0) < 100)

  const questions: Array<string | false | undefined | null> = [
    moving && pulse?.period &&
      `What happened to ${words(moving.label)} in ${pulse.period.phrase}?`,
    measure && by && `Which ${by} has the highest ${measure}?`,
    measure && pulse?.period && `How has ${measure} changed month by month?`,
    measure && other && `Compare ${measure} by ${other}`,
    !measure && by && `How many rows are there for each ${by}?`,
    gap && `How many rows have no ${words(gap.name)}?`,
    'How many rows are there?',
  ]
  return questions.filter((q): q is string => Boolean(q)).slice(0, 4)
}
