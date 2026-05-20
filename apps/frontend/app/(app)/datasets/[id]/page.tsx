'use client'

import { use } from 'react'
import Link from 'next/link'
import { motion } from 'framer-motion'
import {
  AlertCircle,
  ArrowLeft,
  Code,
  Database,
  FileSpreadsheet,
  Globe,
  Loader2,
  MessageSquare,
  Sparkles,
} from 'lucide-react'

import { DataTable } from '@/components/charts'
import { useDataset, useDatasetPreview } from '@/hooks/use-datasets'
import { formatNumber, relativeTime } from '@/lib/utils'

const SOURCE_ICON: Record<string, typeof FileSpreadsheet> = {
  csv: FileSpreadsheet,
  xlsx: FileSpreadsheet,
  xls: FileSpreadsheet,
  parquet: FileSpreadsheet,
  postgres: Database,
  mysql: Database,
  api: Globe,
}

export default function DatasetDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { data, isLoading, error } = useDataset(id)
  const { data: preview } = useDatasetPreview(id)

  if (isLoading) return <DatasetSkeleton />
  if (error || !data) {
    return (
      <div className="border border-destructive/40 bg-destructive/5 p-6">
        <div className="flex items-center gap-3 text-destructive">
          <AlertCircle className="h-5 w-5" />
          <p className="font-mono text-xs uppercase tracking-[0.18em]">Failed to load dataset</p>
        </div>
      </div>
    )
  }

  const isProcessing = data.eda_status === 'pending' || data.eda_status === 'running'
  const isFailed = data.eda_status === 'failed'
  const Icon = SOURCE_ICON[data.source_type] ?? FileSpreadsheet
  const measureCount = data.metrics?.filter((m) => m.kind === 'measure').length ?? 0
  const dimensionCount = data.metrics?.filter((m) => m.kind === 'dimension').length ?? 0

  return (
    <div className="space-y-12">
      {/* ─── Page chrome ─── */}
      <div>
        <Link
          href="/datasets"
          className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground hover:text-vermillion"
        >
          <ArrowLeft className="h-3 w-3" /> All datasets
        </Link>
      </div>

      {/* ─── Masthead ─── */}
      <header className="grid grid-cols-1 gap-8 border-b border-foreground/20 pb-8 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <span className="eyebrow">
            Dossier · {data.source_type} · {relativeTime(data.created_at)}
          </span>
          <h1
            className="mt-3 font-serif text-5xl font-light leading-[0.95] tracking-tightest sm:text-6xl"
            style={{ fontVariationSettings: '"opsz" 144' }}
          >
            {data.name}
          </h1>

          <dl className="mt-6 grid grid-cols-3 gap-x-6 border-y border-foreground/15 py-4 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            <Stat label="Rows" value={data.row_count != null ? formatNumber(data.row_count) : '—'} />
            <Stat label="Columns" value={data.col_count != null ? String(data.col_count) : '—'} />
            <Stat label="Source" value={data.source_type} />
            <Stat label="Status" value={data.eda_status} accent />
            <Stat label="Measures" value={String(measureCount)} />
            <Stat label="Dimensions" value={String(dimensionCount)} />
          </dl>
        </div>

        {/* CTA column */}
        <div className="flex flex-col gap-3">
          <Link
            href={`/datasets/${id}/chat`}
            className={`group inline-flex items-center justify-between gap-2 border border-foreground bg-foreground px-5 py-4 font-mono text-[10px] uppercase tracking-[0.2em] text-background transition-colors hover:bg-vermillion hover:border-vermillion ${
              isProcessing || isFailed ? 'pointer-events-none opacity-40' : ''
            }`}
          >
            <span className="flex items-center gap-2">
              <MessageSquare className="h-3 w-3" />
              Ask AI a question
            </span>
            <span className="transition-transform group-hover:translate-x-1">→</span>
          </Link>

          <Link
            href={`/datasets/${id}/sql`}
            className={`group inline-flex items-center justify-between gap-2 border border-foreground/40 bg-paper-card px-5 py-4 font-mono text-[10px] uppercase tracking-[0.2em] transition-colors hover:border-foreground hover:bg-paper-soft ${
              isProcessing || isFailed ? 'pointer-events-none opacity-40' : ''
            }`}
          >
            <span className="flex items-center gap-2">
              <Code className="h-3 w-3" />
              Open SQL editor
            </span>
            <span className="transition-transform group-hover:translate-x-1">→</span>
          </Link>

          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            Multi-turn · Streaming · Cache-aware
          </p>
        </div>
      </header>

      {/* Processing / failure banner */}
      {isProcessing && (
        <motion.section
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          className="flex items-center gap-4 border-l-2 border-vermillion bg-paper-soft p-5"
        >
          <Loader2 className="h-5 w-5 animate-spin text-vermillion" />
          <div>
            <span className="eyebrow">In progress</span>
            <p className="mt-1 font-serif text-lg italic">
              Cleaning, profiling, and composing the semantic layer…
            </p>
            <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
              This page refreshes automatically every 3 seconds.
            </p>
          </div>
        </motion.section>
      )}

      {isFailed && (
        <section className="border-l-2 border-destructive bg-destructive/5 p-5">
          <span className="eyebrow text-destructive">Analysis failed</span>
          <p className="mt-1 font-serif text-lg italic text-destructive">
            We couldn&apos;t complete the EDA pipeline.
          </p>
          <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            Check the backend logs or try re-uploading.
          </p>
        </section>
      )}

      {/* ─── Main body — only when ready ─── */}
      {!isProcessing && !isFailed && (
        <>
          {/* KPIs */}
          {data.kpis && data.kpis.length > 0 && (
            <section>
              <SectionHeader eyebrow="Indicators" title="Key metrics" />
              <div className="grid grid-cols-2 gap-px border border-foreground/20 bg-foreground/20 sm:grid-cols-4">
                {data.kpis.map((k, i) => (
                  <div key={i} className="bg-paper-card p-5">
                    <span className="eyebrow block">{k.label}</span>
                    <div
                      className="mt-2 font-serif text-3xl font-light tabular leading-none"
                      style={{ fontVariationSettings: '"opsz" 144' }}
                    >
                      {typeof k.value === 'number' ? formatNumber(k.value) : k.value}
                      {k.unit && (
                        <span className="ml-1 font-mono text-xs uppercase tracking-[0.18em] text-muted-foreground">
                          {k.unit}
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* AI summary */}
          {data.ai_summary && (
            <section>
              <SectionHeader eyebrow="Editorial" title="The summary" />
              <article className="relative border-y border-foreground/30 py-8">
                <div className="absolute left-0 top-0 grid h-7 w-7 -translate-y-1/2 place-items-center bg-paper-card font-serif text-base italic text-vermillion">
                  ¶
                </div>
                <p className="dropcap font-serif text-xl leading-relaxed">{data.ai_summary}</p>
                <footer className="mt-4 flex items-center gap-2 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
                  <Sparkles className="h-3 w-3 text-vermillion" />
                  Composed by Gemini 2.5 Flash
                </footer>
              </article>
            </section>
          )}

          {/* Metrics / semantic layer */}
          {data.metrics?.length > 0 && (
            <section>
              <SectionHeader
                eyebrow={`Semantic layer · ${data.metrics.length} auto-generated`}
                title="Dimensions & measures"
              />
              <div className="grid gap-px border border-foreground/20 bg-foreground/20 sm:grid-cols-2 lg:grid-cols-3">
                {data.metrics.map((m) => (
                  <article key={m.id} className="bg-paper-card p-4">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-sm font-medium tabular text-foreground">
                        {m.name}
                      </span>
                      <span
                        className={`border px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.18em] ${
                          m.kind === 'measure'
                            ? 'border-vermillion text-vermillion'
                            : 'border-foreground/30 text-muted-foreground'
                        }`}
                      >
                        {m.kind}
                      </span>
                    </div>
                    <code className="mt-2 block break-all font-mono text-[11px] text-muted-foreground">
                      {m.expression}
                    </code>
                    {m.description && (
                      <p className="mt-2 font-serif text-xs italic leading-relaxed text-muted-foreground">
                        {m.description}
                      </p>
                    )}
                  </article>
                ))}
              </div>
            </section>
          )}

          {/* Data preview */}
          {preview && preview.rows.length > 0 && (
            <section>
              <SectionHeader
                eyebrow={`Preview · first ${preview.rows.length} rows`}
                title="The raw data"
              />
              <DataTable
                columns={Object.keys(preview.rows[0] ?? {})}
                rows={preview.rows.map((r) => Object.values(r))}
                pageSize={20}
                maxHeight={520}
              />
            </section>
          )}
        </>
      )}
    </div>
  )
}

function Stat({ label, value, accent }: { label: string; value: string; accent?: boolean }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd
        className={`tabular mt-0.5 text-base text-foreground ${
          accent ? 'font-serif italic text-vermillion' : 'font-mono'
        }`}
      >
        {value}
      </dd>
    </div>
  )
}

function SectionHeader({ eyebrow, title }: { eyebrow: string; title: string }) {
  return (
    <header className="mb-4 border-b border-foreground/20 pb-2">
      <span className="eyebrow block">{eyebrow}</span>
      <h2
        className="mt-1 font-serif text-3xl font-light italic leading-tight tracking-tightest"
        style={{ fontVariationSettings: '"opsz" 144' }}
      >
        {title}
      </h2>
    </header>
  )
}

function DatasetSkeleton() {
  return (
    <div className="space-y-10">
      <div className="h-3 w-32 animate-pulse bg-foreground/10" />
      <div className="space-y-4">
        <div className="h-4 w-40 animate-pulse bg-foreground/10" />
        <div className="h-16 w-2/3 animate-pulse bg-foreground/10" />
      </div>
      <div className="grid grid-cols-4 gap-px border border-foreground/20 bg-foreground/20">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="h-24 animate-pulse bg-paper-soft" />
        ))}
      </div>
    </div>
  )
}
