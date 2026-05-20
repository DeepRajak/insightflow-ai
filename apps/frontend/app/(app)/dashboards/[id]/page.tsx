'use client'

import { use, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { motion } from 'framer-motion'
import {
  ArrowLeft,
  Check,
  Copy,
  Globe,
  Loader2,
  Lock,
  Pencil,
  Save,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'

import {
  DashboardCanvas,
  WidgetSidebar,
  genId,
  type Widget,
} from '@/components/dashboard'
import {
  useDashboard,
  useDeleteDashboard,
  useToggleShare,
  useUpdateDashboard,
} from '@/hooks/use-dashboards'
import { ApiError } from '@/lib/api'

export default function DashboardBuilderPage({
  params,
}: {
  params: Promise<{ id: string }>
}) {
  const { id } = use(params)
  const router = useRouter()
  const { data, isLoading } = useDashboard(id)
  const update = useUpdateDashboard(id)
  const remove = useDeleteDashboard()
  const share = useToggleShare(id)

  const [widgets, setWidgets] = useState<Widget[]>([])
  const [name, setName] = useState('')
  const [editingName, setEditingName] = useState(false)
  const [dirty, setDirty] = useState(false)

  // Hydrate from server once data lands
  useEffect(() => {
    if (data) {
      const hydrated = (data.widgets ?? []).map((w, i) => ({
        ...(w as object),
        id: (w as { id?: string }).id ?? genId(),
        size: (w as { size?: number }).size ?? 6,
      })) as Widget[]
      setWidgets(hydrated)
      setName(data.name)
      setDirty(false)
    }
  }, [data])

  const totalWidgets = widgets.length

  function handleChange(next: Widget[]) {
    setWidgets(next)
    setDirty(true)
  }

  function addChart(queryId: string) {
    handleChange([
      ...widgets,
      { id: genId(), type: 'chart', query_id: queryId, size: 6 },
    ])
  }

  function addKpi() {
    handleChange([
      ...widgets,
      {
        id: genId(),
        type: 'kpi_card',
        size: 4,
        config: { label: 'NEW METRIC', value: '0' },
      },
    ])
  }

  function addText() {
    handleChange([
      ...widgets,
      {
        id: genId(),
        type: 'text',
        size: 6,
        config: { body: '' },
      },
    ])
  }

  function addFilter() {
    handleChange([
      ...widgets,
      {
        id: genId(),
        type: 'filter',
        size: 12,
        config: { label: 'Filter', field: '', kind: 'select' },
      },
    ])
  }

  async function save() {
    try {
      // Strip server-hydrated fields before sending — backend re-hydrates on GET
      const layout = widgets.map(({ id: wid, type, size, ...rest }) => {
        if (type === 'chart') {
          const c = rest as Record<string, unknown>
          return { id: wid, type, size, query_id: c.query_id }
        }
        return { id: wid, type, size, ...rest }
      })
      await update.mutateAsync({ name, layout_json: layout })
      setDirty(false)
      toast.success('Dashboard saved')
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Save failed')
    }
  }

  async function handleShare() {
    try {
      const updated = await share.mutateAsync()
      toast.success(updated.is_public ? 'Public link enabled' : 'Public link disabled')
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Could not toggle sharing')
    }
  }

  function copyLink() {
    if (!data?.public_slug) return
    const url = `${window.location.origin}/d/${data.public_slug}`
    navigator.clipboard.writeText(url)
    toast.success('Public link copied')
  }

  if (isLoading) {
    return <div className="h-96 animate-pulse border border-foreground/10 bg-paper-soft" />
  }
  if (!data) {
    return (
      <div className="border border-destructive/40 p-6">
        <p className="font-mono text-xs uppercase tracking-[0.18em] text-destructive">
          Dashboard not found.
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-8">
      {/* Back */}
      <Link
        href="/dashboards"
        className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground hover:text-vermillion"
      >
        <ArrowLeft className="h-3 w-3" /> All dashboards
      </Link>

      {/* Title bar */}
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-foreground/20 pb-4">
        <div className="flex-1 min-w-0">
          <span className="eyebrow">Composition · {totalWidgets} widgets</span>
          {editingName ? (
            <input
              value={name}
              onChange={(e) => {
                setName(e.target.value)
                setDirty(true)
              }}
              onBlur={() => setEditingName(false)}
              autoFocus
              className="mt-2 block w-full max-w-3xl border-0 border-b-2 border-vermillion bg-transparent px-0 font-serif text-4xl font-light italic leading-tight tracking-tightest focus:outline-none focus:ring-0 sm:text-5xl"
              style={{ fontVariationSettings: '"opsz" 144' }}
            />
          ) : (
            <h1
              onClick={() => setEditingName(true)}
              className="mt-2 inline-flex cursor-text items-center gap-3 font-serif text-4xl font-light leading-tight tracking-tightest sm:text-5xl"
              style={{ fontVariationSettings: '"opsz" 144' }}
            >
              {name}
              <Pencil className="h-4 w-4 text-muted-foreground" />
            </h1>
          )}
        </div>

        {/* Action bar */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleShare}
            disabled={share.isPending}
            className="inline-flex items-center gap-2 border border-foreground/40 bg-paper-card px-3 py-2 font-mono text-[10px] uppercase tracking-[0.18em] hover:border-foreground"
            title="Toggle public sharing"
          >
            {data.is_public ? (
              <>
                <Globe className="h-3 w-3 text-forest" /> Public
              </>
            ) : (
              <>
                <Lock className="h-3 w-3" /> Private
              </>
            )}
          </button>

          {data.is_public && data.public_slug && (
            <button
              onClick={copyLink}
              className="inline-flex items-center gap-2 border border-foreground/40 bg-paper-card px-3 py-2 font-mono text-[10px] uppercase tracking-[0.18em] hover:border-foreground"
            >
              <Copy className="h-3 w-3" />
              Copy /d/{data.public_slug}
            </button>
          )}

          <button
            onClick={() => {
              if (confirm(`Delete dashboard “${data.name}”?`)) {
                remove.mutate(id, {
                  onSuccess: () => {
                    toast.success('Deleted')
                    router.push('/dashboards')
                  },
                })
              }
            }}
            className="inline-flex items-center gap-2 border border-foreground/40 bg-paper-card px-3 py-2 font-mono text-[10px] uppercase tracking-[0.18em] hover:border-vermillion hover:text-vermillion"
          >
            <Trash2 className="h-3 w-3" />
            Delete
          </button>

          <button
            onClick={save}
            disabled={!dirty || update.isPending}
            className="inline-flex items-center gap-2 border border-foreground bg-foreground px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] text-background transition-colors hover:bg-vermillion hover:border-vermillion disabled:opacity-40"
          >
            {update.isPending ? (
              <Loader2 className="h-3 w-3 animate-spin" />
            ) : dirty ? (
              <Save className="h-3 w-3" />
            ) : (
              <Check className="h-3 w-3" />
            )}
            {update.isPending ? 'Saving' : dirty ? 'Save changes' : 'Saved'}
          </button>
        </div>
      </header>

      {/* Layout: sidebar + canvas */}
      <motion.div
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4 }}
        className="grid gap-8 lg:grid-cols-[260px_1fr]"
      >
        <WidgetSidebar
          onAddChart={addChart}
          onAddKpi={addKpi}
          onAddText={addText}
          onAddFilter={addFilter}
        />
        <DashboardCanvas widgets={widgets} onChange={handleChange} editable />
      </motion.div>
    </div>
  )
}
