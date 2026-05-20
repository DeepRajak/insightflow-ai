'use client'

/**
 * WidgetSidebar — the toolbox that lives next to the dashboard canvas.
 *
 * Shows pinned queries (drag onto canvas, or click to add) plus quick-add
 * buttons for KPI / Text / Filter widgets.
 */
import { useQuery } from '@tanstack/react-query'
import {
  Calendar,
  Filter,
  Layers,
  ListChecks,
  Pin,
  Type,
} from 'lucide-react'

import { api } from '@/lib/api'
import { useDatasets } from '@/hooks/use-datasets'

interface Props {
  onAddChart: (queryId: string) => void
  onAddKpi: () => void
  onAddText: () => void
  onAddFilter: () => void
}

export function WidgetSidebar({ onAddChart, onAddKpi, onAddText, onAddFilter }: Props) {
  const { data: datasets } = useDatasets()

  return (
    <aside className="space-y-6">
      {/* Add primitives */}
      <section>
        <h3 className="eyebrow mb-3">Add widgets</h3>
        <div className="grid grid-cols-2 gap-2">
          <AddBtn icon={<Layers className="h-3.5 w-3.5" />} label="KPI" onClick={onAddKpi} />
          <AddBtn icon={<Type className="h-3.5 w-3.5" />} label="Text" onClick={onAddText} />
          <AddBtn icon={<Filter className="h-3.5 w-3.5" />} label="Filter" onClick={onAddFilter} />
          <AddBtn icon={<Calendar className="h-3.5 w-3.5" />} label="Date" disabled />
        </div>
      </section>

      {/* Pinned queries from each dataset */}
      <section>
        <h3 className="eyebrow mb-3 flex items-center gap-2">
          <Pin className="h-3 w-3" /> Pinned queries
        </h3>

        {!datasets?.length && (
          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            No datasets yet.
          </p>
        )}

        <ul className="space-y-4">
          {datasets?.filter((d) => d.eda_status === 'done').map((d) => (
            <DatasetPinnedSection key={d.id} datasetId={d.id} datasetName={d.name} onAdd={onAddChart} />
          ))}
        </ul>
      </section>
    </aside>
  )
}

function AddBtn({
  icon, label, onClick, disabled,
}: { icon: React.ReactNode; label: string; onClick?: () => void; disabled?: boolean }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="group inline-flex items-center justify-between gap-1.5 border border-foreground/20 bg-paper-card px-3 py-2 font-mono text-[10px] uppercase tracking-[0.18em] transition-all hover:border-vermillion hover:bg-vermillion hover:text-paper-card disabled:cursor-not-allowed disabled:opacity-40"
    >
      <span className="flex items-center gap-1.5">
        {icon} {label}
      </span>
      <span className="text-vermillion group-hover:text-paper-card">+</span>
    </button>
  )
}

function DatasetPinnedSection({
  datasetId,
  datasetName,
  onAdd,
}: {
  datasetId: string
  datasetName: string
  onAdd: (queryId: string) => void
}) {
  const { data } = useQuery({
    queryKey: ['queries', datasetId, 'pinned'],
    queryFn: () => api.queries.history(datasetId),
    select: (rows) => rows.filter((r) => r.is_pinned),
  })

  if (!data || data.length === 0) {
    return (
      <li>
        <p className="border-l-2 border-foreground/10 pl-2 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          {datasetName} · no pins
        </p>
      </li>
    )
  }

  return (
    <li>
      <p className="mb-2 border-l-2 border-foreground/40 pl-2 font-mono text-[10px] uppercase tracking-[0.18em] text-foreground">
        {datasetName}
      </p>
      <ul className="space-y-1">
        {data.map((q) => (
          <li key={q.id}>
            <button
              onClick={() => onAdd(q.id)}
              className="group flex w-full items-center gap-2 border border-transparent px-2 py-1.5 text-left transition-colors hover:border-vermillion/40 hover:bg-vermillion/5"
            >
              <ListChecks className="h-3 w-3 shrink-0 text-vermillion" />
              <span className="truncate font-serif text-sm italic leading-snug">
                {q.input_text || q.generated_sql?.slice(0, 60) || 'Untitled'}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </li>
  )
}
