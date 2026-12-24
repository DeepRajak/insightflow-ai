import { plainName, splitsOf } from '@/components/datasets/facts'
import type { DatasetDetail } from '@/lib/api'

const MOST = 6

/** What the data can be asked about, beside the conversation on a wide screen. */
export function ColumnsAside({ dataset, onPick }: { dataset: DatasetDetail; onPick: (words: string) => void }) {
  const parts = [
    { title: 'Figures', names: dataset.metrics.filter((m) => m.kind === 'measure').map((m) => m.name) },
    { title: 'Ways to split them', names: splitsOf(dataset).map((m) => m.name) },
  ].filter((p) => p.names.length)
  if (!parts.length) return null
  return (
    <aside aria-label="What you can ask about" className="hidden space-y-6 self-start lg:sticky lg:top-24 lg:block lg:max-h-[calc(100dvh-8rem)] lg:overflow-y-auto">
      {parts.map(({ title, names }) => (
        <section key={title}>
          <h2 className="font-medium">{title}</h2>
          <ul className="mt-2 border-t border-ink/20">
            {names.slice(0, MOST).map((name) => (
              <li key={name} className="border-b border-ink/20">
                <button
                  type="button"
                  onClick={() => onPick(plainName(name).toLowerCase())}
                  className="min-h-10 w-full break-words px-1 py-2 text-left text-sm hover:bg-ink hover:text-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink"
                >
                  {plainName(name)}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <p className="text-sm text-ink-mute">Press one to put it in your question.</p>
    </aside>
  )
}
