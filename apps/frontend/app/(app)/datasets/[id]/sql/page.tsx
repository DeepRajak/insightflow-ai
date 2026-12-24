'use client'

import { useQueryClient } from '@tanstack/react-query'
import { Play } from 'lucide-react'
import Link from 'next/link'
import { use, useEffect, useRef, useState } from 'react'

import { PageProblem } from '@/components/brief/page-problem'
import { askAbout } from '@/components/datasets/facts'
import { action } from '@/components/shared/action'
import { PageHead } from '@/components/shared/page-head'
import { workspaceKey } from '@/hooks/poll'
import { isReading, useDataset } from '@/hooks/use-datasets'
import { useRunSQLQuery } from '@/hooks/use-queries'
import { ApiError, type DatasetDetail } from '@/lib/api'
import { ColumnList } from './column-list'
import { explain } from './problem'
import { RecentQueries } from './recent-queries'
import { Result } from './result'
import { insertText, SqlEditor } from './sql-editor'
import { StartFrom } from './start-from'

const STARTER = 'SELECT *\nFROM data\nLIMIT 100'

export default function SqlPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { data, error, refetch } = useDataset(id)

  if (error && !data) {
    return <PageProblem error={error} what="dataset" back={{ href: '/datasets', label: 'See your datasets' }} onRetry={() => void refetch()} />
  }
  return (
    <div className="space-y-8">
      <PageHead
        title={data ? `Query ${data.name}` : 'Write a query'}
        back={{ href: `/datasets/${id}`, label: 'Back to the dataset' }}
        actions={<Link href={askAbout(id)} className={action('secondary')}>Ask in plain words instead</Link>}
      >
        Your rows are in one table called <code className="font-mono text-[0.95em] text-ink">data</code>. A query can read it but not
        change it, and up to 1,000 rows come back. The language is DuckDB SQL, which is close to Postgres.
      </PageHead>
      {data ? (
        data.eda_status === 'done' ? <Workbench key={id} dataset={data} /> : (
          <p role="status" className="max-w-lg leading-relaxed">
            {isReading(data)
              ? 'This dataset is still being read. The editor opens by itself when it is done.'
              : 'This dataset could not be read, so there is nothing to query yet. Its page says what went wrong.'}
          </p>
        )
      ) : (
        <div aria-hidden className="grid gap-8 motion-safe:animate-pulse lg:grid-cols-[minmax(0,1fr)_17rem]">
          <div className="h-72 border border-ink/20 bg-ink/5" />
          <div className="h-72 bg-ink/5" />
        </div>
      )}
    </div>
  )
}

const DRAFT = 'ifa_sql_draft'

/** A query sent here by a "Run it yourself" button. */
function sentHere(datasetId: string): string | null {
  try {
    const draft = JSON.parse(sessionStorage.getItem(DRAFT) ?? 'null') as { dataset_id?: string; sql?: string } | null
    return draft?.dataset_id === datasetId ? draft.sql || null : null
  } catch {
    return null
  }
}

function Workbench({ dataset }: { dataset: DatasetDetail }) {
  const { id } = dataset
  const qc = useQueryClient()
  const run = useRunSQLQuery()
  const box = useRef<HTMLTextAreaElement>(null)
  const kept = ['sql-draft', workspaceKey(), id]
  // This part is only shown once the dataset is here, so never on the server: storage can be read at once.
  const [sql, setSql] = useState(() => sentHere(id) ?? qc.getQueryData<string>(kept) ?? STARTER)

  // Unsent work is still here after a look at another page, and gone after signing out.
  function change(text: string) {
    setSql(text)
    qc.setQueryDefaults(kept, { gcTime: Infinity })
    qc.setQueryData(kept, text)
  }

  // Someone who came to write starts in the editor. On a phone that would open the keyboard.
  useEffect(() => {
    if (window.matchMedia('(pointer: fine)').matches) box.current?.focus({ preventScroll: true })
    // Used once, so a later visit does not bring it back.
    if (sentHere(id)) sessionStorage.removeItem(DRAFT)
  }, [id])

  function start() {
    if (sql.trim() && !run.isPending) run.mutate({ dataset_id: id, sql })
  }

  const ran = run.variables?.sql ?? ''
  const refused = run.error instanceof ApiError && run.error.status === 400
  const problem = run.error ? (refused ? explain(run.error.message, ran) : { text: run.error.message, at: null, original: null }) : null
  // Once the text has changed, the place no longer points at the right word.
  const at = ran === sql ? (problem?.at ?? null) : null

  return (
    <div className="grid gap-x-10 gap-y-8 lg:grid-cols-[minmax(0,1fr)_17rem]">
      <div className="min-w-0">
        <div className="border border-ink bg-paper-card">
          <SqlEditor box={box} value={sql} onChange={change} onRun={start} mark={at} invalid={Boolean(problem)} describedBy="sql-hint sql-problem" />
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-ink/20 p-3">
            <p id="sql-hint" className="hidden text-sm text-ink-mute sm:block">
              Ctrl+Enter runs it (⌘ Enter on a Mac). Tab indents. Press Esc first to leave with Tab.
            </p>
            <button type="button" onClick={start} disabled={run.isPending || !sql.trim()} className={action()}>
              <Play className="h-3.5 w-3.5" aria-hidden /> {run.isPending ? 'Running…' : 'Run the query'}
            </button>
          </div>
        </div>
        <div id="sql-problem" role="alert">
          {problem && (
            <div className="mt-4 border-l-2 border-ink pl-5">
              <p className="break-words leading-relaxed">
                {at && <span className="font-medium">Line {at.line}: </span>}{problem.text}
              </p>
              <div className="flex flex-wrap items-center gap-x-5">
                {at && (
                  <button
                    type="button"
                    onClick={() => { box.current?.focus(); box.current?.setSelectionRange(at.from, at.to) }}
                    className={action('quiet', 'min-h-10')}
                  >
                    Go to it
                  </button>
                )}
                {!refused && <button type="button" onClick={start} className={action('quiet', 'min-h-10')}>Try again</button>}
              </div>
              {problem.original && (
                <details className="text-sm text-ink-mute">
                  <summary className="min-h-10 cursor-pointer py-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">What the database said</summary>
                  <pre className="overflow-x-auto whitespace-pre-wrap break-words font-mono text-xs leading-relaxed">{problem.original}</pre>
                </details>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Last on a phone, where the result has to follow the query it came from. */}
      <aside className="order-last space-y-8 lg:order-none lg:row-span-2">
        <ColumnList dataset={dataset} onPick={(name) => insertText(box.current, name)} />
        <RecentQueries datasetId={id} onPick={(old) => insertText(box.current, old, true)} />
      </aside>

      <div className="min-w-0">
        <p role="status" className="sr-only">
          {run.isPending ? 'Running the query.' : run.data ? `${run.data.result_data.rows.length} rows came back.` : ''}
        </p>
        {run.isPending && <div aria-hidden className="h-64 bg-ink/5 motion-safe:animate-pulse" />}
        {!run.data && !run.isPending && !problem && (
          <StartFrom dataset={dataset} onPick={(query) => insertText(box.current, query, true)} />
        )}
        {run.data && <Result key={run.data.query_id} answer={run.data} sql={ran} dataset={dataset} />}
      </div>
    </div>
  )
}
