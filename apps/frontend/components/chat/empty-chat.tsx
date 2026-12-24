import { KeptLine } from '@/components/datasets/kept-line'
import type { DatasetDetail } from '@/lib/api'
import { shortDate } from '@/lib/utils'
import { starterQuestions } from './starters'
import { SuggestedQuestions } from './suggested-questions'

/** What someone sees before their first question: where to begin, what the data covers, and what happens. */
export function EmptyChat({ dataset, onPick, disabled }: { dataset: DatasetDetail; onPick: (q: string) => void; disabled?: boolean }) {
  const rows = dataset.row_count
  const until = dataset.newest_date
  return (
    <div className="max-w-3xl py-2 sm:py-4">
      <h2 className="heading-display text-3xl">Good questions to start with</h2>
      <p className="mb-5 mt-2 leading-relaxed text-ink-mute">
        Or ask your own in plain words.{rows != null && ` There are ${rows.toLocaleString('en-US')} rows here`}
        {rows != null && until && `, the newest from ${shortDate(until)} ${until.slice(0, 4)}`}
        {rows != null && '.'}
      </p>
      <SuggestedQuestions large questions={starterQuestions(dataset)} onPick={onPick} disabled={disabled} />
      <p className="mt-6 leading-relaxed text-ink-mute">
        The AI writes a query and the database runs it. The figures in the answer are then checked against the result.
        You can read the query and the checks under each answer.
      </p>
      <KeptLine id={dataset.id} className="mt-3" />
    </div>
  )
}
