'use client'

/**
 * SQL Editor page — Monaco-powered, two-pane (editor / results), with
 * query history sidebar. The editor is dynamically imported so its 1.5MB
 * bundle doesn't ship with the rest of the app.
 */
import { use, useEffect, useMemo, useState } from 'react'
import dynamic from 'next/dynamic'
import Link from 'next/link'
import { useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Code2, History, Loader2, Pin, Play } from 'lucide-react'
import { toast } from 'sonner'

import { DataTable } from '@/components/charts'
import { useDataset } from '@/hooks/use-datasets'
import { usePinQuery, useQueryHistory, useRunSQLQuery } from '@/hooks/use-queries'
import { ApiError } from '@/lib/api'
import { relativeTime } from '@/lib/utils'

const MonacoEditor = dynamic(() => import('@monaco-editor/react'), {
  ssr: false,
  loading: () => (
    <div className="flex h-64 items-center justify-center font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
      Loading editor…
    </div>
  ),
})

const STARTER_SQL = (table: string) =>
  `-- ${table}\nSELECT *\nFROM data\nLIMIT 100;\n`

export default function SqlEditorPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const qc = useQueryClient()
  const { data: dataset } = useDataset(id)
  const { data: history } = useQueryHistory(id)
  const run = useRunSQLQuery()
  const pin = usePinQuery()
  const [sql, setSql] = useState('')
  const [result, setResult] = useState<{ columns: string[]; rows: unknown[][]; ms?: number; queryId?: string } | null>(null)

  // Seed editor with a starter query once the dataset loads
  useEffect(() => {
    if (!sql && dataset) setSql(STARTER_SQL(dataset.name))
  }, [dataset]) // eslint-disable-line react-hooks/exhaustive-deps

  // Cmd/Ctrl+Enter to run
  useEffect(() => {
    function handler(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        e.preventDefault()
        execute()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [sql, run.isPending]) // eslint-disable-line react-hooks/exhaustive-deps

  const sqlHistory = useMemo(
    () => (history ?? []).filter((q) => q.type === 'sql' && q.generated_sql),
    [history],
  )

  async function execute() {
    if (!sql.trim() || run.isPending || !dataset) return
    try {
      const res = await run.mutateAsync({ dataset_id: dataset.id, sql })
      setResult({ ...res.result_data, ms: res.execution_ms ?? undefined, queryId: res.query_id })
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Query failed')
    }
  }

  function loadHistory(sqlText: string) {
    setSql(sqlText)
  }

  function pinResult() {
    if (!result?.queryId) return
    pin.mutate(result.queryId, {
      onSuccess: () => toast.success('Pinned — find it in dashboards'),
      onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not pin'),
    })
  }

  return (
    <div className="space-y-6">
      <Link
        href={`/datasets/${id}`}
        className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground hover:text-vermillion"
      >
        <ArrowLeft className="h-3 w-3" /> Back to dataset
      </Link>

      <header className="border-b border-foreground/20 pb-4">
        <span className="eyebrow">Workshop · SQL editor</span>
        <h1
          className="mt-2 font-serif text-4xl font-light leading-tight tracking-tightest sm:text-5xl"
          style={{ fontVariationSettings: '"opsz" 144' }}
        >
          Write SQL on{' '}
          <span className="italic text-vermillion">{dataset?.name ?? '…'}</span>
        </h1>
        <p className="mt-2 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          DuckDB dialect · table named <span className="text-foreground">data</span> · LIMIT 1000
          auto-appended · ⌘↵ to run
        </p>
      </header>

      <div className="grid gap-6 lg:grid-cols-[1fr_240px]">
        {/* Editor + result */}
        <div className="space-y-4">
          <div className="border border-foreground/20 bg-paper-card">
            <div className="flex items-center justify-between border-b border-foreground/15 px-3 py-2">
              <span className="eyebrow flex items-center gap-1.5">
                <Code2 className="h-3 w-3" /> Query
              </span>
              <button
                onClick={execute}
                disabled={run.isPending || !sql.trim()}
                className="inline-flex items-center gap-1.5 border border-foreground bg-foreground px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-background hover:bg-vermillion hover:border-vermillion disabled:opacity-40"
              >
                {run.isPending ? <Loader2 className="h-3 w-3 animate-spin" /> : <Play className="h-3 w-3" />}
                Run query
              </button>
            </div>
            <MonacoEditor
              height="280px"
              language="sql"
              theme="vs"
              value={sql}
              onChange={(v) => setSql(v ?? '')}
              options={{
                fontFamily: 'IBM Plex Mono, ui-monospace, monospace',
                fontSize: 13,
                minimap: { enabled: false },
                scrollBeyondLastLine: false,
                lineNumbers: 'on',
                renderLineHighlight: 'gutter',
                padding: { top: 12, bottom: 12 },
                wordWrap: 'on',
                tabSize: 2,
              }}
            />
          </div>

          {/* Result */}
          {result && (
            <section className="space-y-3">
              <header className="flex items-center justify-between border-b border-foreground/15 pb-2">
                <div>
                  <span className="eyebrow">Result</span>
                  <p className="mt-1 font-serif text-xl italic">
                    {result.rows.length} rows
                    {result.ms != null && (
                      <span className="ml-2 font-mono text-xs uppercase tracking-[0.18em] text-muted-foreground">
                        · {result.ms}ms
                      </span>
                    )}
                  </p>
                </div>
                {result.queryId && (
                  <button
                    onClick={pinResult}
                    disabled={pin.isPending}
                    className="inline-flex items-center gap-1.5 border border-vermillion px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-vermillion hover:bg-vermillion hover:text-paper-card disabled:opacity-40"
                  >
                    <Pin className="h-3 w-3" />
                    Pin result
                  </button>
                )}
              </header>
              <DataTable columns={result.columns} rows={result.rows} maxHeight={420} />
            </section>
          )}
        </div>

        {/* History sidebar */}
        <aside className="space-y-3">
          <h3 className="eyebrow flex items-center gap-1.5">
            <History className="h-3 w-3" /> History
          </h3>
          {sqlHistory.length === 0 ? (
            <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
              No queries yet.
            </p>
          ) : (
            <ul className="space-y-2">
              {sqlHistory.slice(0, 10).map((q) => (
                <li key={q.id}>
                  <button
                    onClick={() => loadHistory(q.generated_sql ?? '')}
                    className="group block w-full border border-foreground/15 bg-paper-card p-2 text-left transition-all hover:border-vermillion hover:shadow-[2px_2px_0_#0a0a0a]"
                  >
                    <code className="line-clamp-3 block font-mono text-[10px] text-foreground/80">
                      {(q.generated_sql ?? '').slice(0, 80)}
                    </code>
                    <div className="mt-1 flex items-center justify-between font-mono text-[9px] uppercase tracking-[0.16em] text-muted-foreground">
                      <span>{relativeTime(q.created_at)}</span>
                      {q.is_pinned && <Pin className="h-3 w-3 text-vermillion" />}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>
      </div>
    </div>
  )
}
