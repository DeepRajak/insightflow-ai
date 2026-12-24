'use client'

import { action } from '@/components/shared/action'
import { useQueryHistory } from '@/hooks/use-queries'
import { relativeTime } from '@/lib/utils'

const SHOWN = 10

/** SQL run on this dataset before, each query once, newest first. */
export function RecentQueries({ datasetId, onPick }: { datasetId: string; onPick: (sql: string) => void }) {
  const { data, isError, refetch } = useQueryHistory(datasetId)
  const seen = new Set<string>()
  const recent = (data ?? []).filter((q) => {
    const sql = q.type === 'sql' ? q.generated_sql?.trim() : null
    return sql && !seen.has(sql) && seen.add(sql)
  }).slice(0, SHOWN)

  return (
    <section aria-labelledby="recent">
      <h2 id="recent" className="font-medium">Recent queries</h2>
      {!data ? (
        isError ? (
          <p className="mt-1 text-sm text-ink-mute">
            These did not load.{' '}
            <button type="button" onClick={() => void refetch()} className={action('quiet', 'min-h-10')}>Try again</button>
          </p>
        ) : (
          <div aria-hidden className="mt-2 space-y-2 motion-safe:animate-pulse">
            <div className="h-12 bg-ink/5" /><div className="h-12 bg-ink/5" />
          </div>
        )
      ) : !recent.length ? (
        <p className="mt-1 text-sm text-ink-mute">Queries run here are kept in this list.</p>
      ) : (
        <>
          <p className="text-sm text-ink-mute">Press one to open it. Ctrl+Z brings yours back.</p>
          <ul className="mt-2 max-h-52 overflow-y-auto border-y border-ink/20 lg:max-h-80">
            {recent.map((q) => (
              <li key={q.id} className="border-b border-ink/10 last:border-0">
                <button
                  type="button"
                  onClick={() => onPick(q.generated_sql ?? '')}
                  className="block w-full px-1 py-2 text-left hover:bg-ink hover:text-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink"
                >
                  <code className="line-clamp-2 break-words font-mono text-xs leading-relaxed">{q.generated_sql?.trim()}</code>
                  <span className="text-xs opacity-70">{relativeTime(q.created_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
