'use client'

import Link from 'next/link'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { motion } from 'framer-motion'
import {
  AlertCircle,
  CheckCircle2,
  ChevronRight,
  Clock,
  Database,
  FileSpreadsheet,
  Globe,
  Loader2,
  Plus,
  Table2,
} from 'lucide-react'

import { ConnectorSelector } from '@/components/upload'
import { useDatasets } from '@/hooks/use-datasets'
import type { DatasetListItem } from '@/lib/api'
import { cn, formatNumber, relativeTime } from '@/lib/utils'

const STATUS = {
  pending: { label: 'awaiting', icon: Clock, accent: 'text-muted-foreground border-foreground/20' },
  running: {
    label: 'analyzing',
    icon: Loader2,
    accent: 'text-vermillion border-vermillion/40',
    spin: true,
  },
  done: { label: 'ready', icon: CheckCircle2, accent: 'text-forest border-forest/40' },
  failed: { label: 'failed', icon: AlertCircle, accent: 'text-destructive border-destructive/40' },
} as const

const ICON_BY_SOURCE: Record<string, typeof FileSpreadsheet> = {
  csv: FileSpreadsheet,
  xlsx: FileSpreadsheet,
  xls: FileSpreadsheet,
  parquet: Table2,
  postgres: Database,
  mysql: Database,
  api: Globe,
}

type Filter = 'all' | 'ready' | 'in_progress' | 'failed'

export default function DatasetsPage() {
  const qc = useQueryClient()
  const { data: datasets, isLoading } = useDatasets()
  const [showConnect, setShowConnect] = useState(false)
  const [filter, setFilter] = useState<Filter>('all')

  function refresh() {
    qc.invalidateQueries({ queryKey: ['datasets'] })
  }

  const filtered = (datasets ?? []).filter((d) => {
    if (filter === 'ready') return d.eda_status === 'done'
    if (filter === 'in_progress') return d.eda_status === 'pending' || d.eda_status === 'running'
    if (filter === 'failed') return d.eda_status === 'failed'
    return true
  })

  const counts = {
    all: datasets?.length ?? 0,
    ready: datasets?.filter((d) => d.eda_status === 'done').length ?? 0,
    in_progress:
      datasets?.filter((d) => d.eda_status === 'pending' || d.eda_status === 'running').length ?? 0,
    failed: datasets?.filter((d) => d.eda_status === 'failed').length ?? 0,
  }

  return (
    <div className="space-y-10">
      {/* Editorial masthead */}
      <header className="border-b border-foreground/20 pb-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <span className="eyebrow">Volume I · Section I</span>
            <h1
              className="mt-2 font-serif text-5xl font-light leading-[0.95] tracking-tightest sm:text-6xl"
              style={{ fontVariationSettings: '"opsz" 144' }}
            >
              The <span className="italic text-vermillion">Datasets</span>
            </h1>
            <p className="mt-3 max-w-xl font-serif text-base italic leading-relaxed text-muted-foreground">
              Every dataset connected to this workspace, with its profile, semantic layer and EDA
              status. Click any title to enter its dossier.
            </p>
          </div>

          <button
            onClick={() => setShowConnect((v) => !v)}
            className="group inline-flex items-center gap-2 border border-foreground bg-foreground px-5 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-background transition-colors hover:bg-vermillion hover:border-vermillion"
          >
            <Plus className="h-3 w-3" />
            {showConnect ? 'Hide connectors' : 'Connect a source'}
          </button>
        </div>
      </header>

      {/* Connector tray (collapsible) */}
      {showConnect && (
        <motion.section
          initial={{ opacity: 0, height: 0 }}
          animate={{ opacity: 1, height: 'auto' }}
          exit={{ opacity: 0, height: 0 }}
          transition={{ duration: 0.4 }}
          className="border border-foreground/20 bg-paper-soft p-6"
        >
          <ConnectorSelector
            onCreated={() => {
              refresh()
              setShowConnect(false)
            }}
          />
        </motion.section>
      )}

      {/* Filters strip */}
      <div className="flex flex-wrap items-center gap-1 border-b border-foreground/10 pb-2 font-mono text-[10px] uppercase tracking-[0.18em]">
        {(['all', 'ready', 'in_progress', 'failed'] as const).map((f) => (
          <button
            key={f}
            onClick={() => setFilter(f)}
            className={cn(
              'border-b-2 px-3 py-2 transition-colors',
              filter === f
                ? 'border-vermillion text-foreground'
                : 'border-transparent text-muted-foreground hover:text-foreground',
            )}
          >
            {f.replace('_', ' ')}{' '}
            <span className="ml-1 tabular text-[9px]">[{counts[f]}]</span>
          </button>
        ))}
      </div>

      {/* List */}
      {isLoading ? (
        <ListSkeleton />
      ) : !datasets?.length ? (
        <EmptyShelf onConnect={() => setShowConnect(true)} />
      ) : (
        <ol className="divide-y divide-foreground/15 border-y border-foreground/15">
          {filtered.map((d, i) => (
            <DatasetRow key={d.id} dataset={d} index={i} />
          ))}
        </ol>
      )}
    </div>
  )
}

function DatasetRow({ dataset, index }: { dataset: DatasetListItem; index: number }) {
  const status = STATUS[dataset.eda_status]
  const SIcon = status.icon
  const SourceIcon = ICON_BY_SOURCE[dataset.source_type] || FileSpreadsheet

  return (
    <motion.li
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: Math.min(index * 0.04, 0.4) }}
    >
      <Link
        href={`/datasets/${dataset.id}`}
        className="group flex flex-wrap items-center gap-6 py-5 transition-colors hover:bg-paper-soft"
      >
        {/* Index number */}
        <span
          className="hidden w-12 shrink-0 font-serif text-3xl italic text-vermillion/60 sm:block"
          style={{ fontVariationSettings: '"opsz" 144' }}
        >
          {String(index + 1).padStart(2, '0')}
        </span>

        {/* Title + meta */}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <SourceIcon className="h-4 w-4 text-muted-foreground" />
            <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
              {dataset.source_type}
            </span>
          </div>
          <h2
            className="mt-1 truncate font-serif text-2xl font-light leading-tight tracking-tightest group-hover:text-vermillion"
            style={{ fontVariationSettings: '"opsz" 144' }}
          >
            {dataset.name}
          </h2>
          <div className="mt-2 flex flex-wrap items-center gap-3 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            <span className="tabular">
              {dataset.row_count != null ? `${formatNumber(dataset.row_count)} rows` : '— rows'}
            </span>
            <span className="opacity-40">×</span>
            <span className="tabular">{dataset.col_count != null ? `${dataset.col_count} cols` : '— cols'}</span>
            <span className="opacity-40">·</span>
            <span>{relativeTime(dataset.created_at)}</span>
          </div>
        </div>

        {/* Status */}
        <span
          className={cn(
            'inline-flex items-center gap-1.5 border px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.18em]',
            status.accent,
          )}
        >
          <SIcon
            className={cn('h-3 w-3', 'spin' in status && status.spin && 'animate-spin')}
          />
          {status.label}
        </span>

        <ChevronRight className="h-4 w-4 text-muted-foreground transition-transform group-hover:translate-x-1 group-hover:text-vermillion" />
      </Link>
    </motion.li>
  )
}

function EmptyShelf({ onConnect }: { onConnect: () => void }) {
  return (
    <div className="relative border border-dashed border-foreground/30 bg-paper-soft p-12 text-center">
      <div className="grain pointer-events-none absolute inset-0 opacity-30" />
      <div className="relative">
        <span className="font-serif text-6xl italic text-vermillion/30">∅</span>
        <h2
          className="mt-4 font-serif text-3xl font-light italic leading-tight"
          style={{ fontVariationSettings: '"opsz" 144' }}
        >
          No datasets yet
        </h2>
        <p className="mx-auto mt-2 max-w-md font-serif text-base italic text-muted-foreground">
          Upload a CSV, or connect a database. The first analysis arrives in under a minute.
        </p>
        <button
          onClick={onConnect}
          className="mt-6 inline-flex items-center gap-2 border border-foreground bg-foreground px-5 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-background hover:bg-vermillion hover:border-vermillion"
        >
          <Plus className="h-3 w-3" />
          Connect your first source
        </button>
      </div>
    </div>
  )
}

function ListSkeleton() {
  return (
    <div className="space-y-4">
      {Array.from({ length: 3 }).map((_, i) => (
        <div key={i} className="flex items-center gap-6 border-b border-foreground/10 py-5">
          <div className="h-10 w-12 animate-pulse bg-foreground/10" />
          <div className="flex-1 space-y-2">
            <div className="h-3 w-24 animate-pulse bg-foreground/10" />
            <div className="h-7 w-2/3 animate-pulse bg-foreground/10" />
            <div className="h-3 w-40 animate-pulse bg-foreground/10" />
          </div>
          <div className="h-6 w-20 animate-pulse bg-foreground/10" />
        </div>
      ))}
    </div>
  )
}
