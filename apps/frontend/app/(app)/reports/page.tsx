'use client'

import { useState } from 'react'
import { motion } from 'framer-motion'
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileText,
  Loader2,
  Plus,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'

import { DeleteDialog } from '@/components/shared/delete-dialog'
import { useDatasets } from '@/hooks/use-datasets'
import { useReports, useCreateReport, useDeleteReport } from '@/hooks/use-reports'
import { api, ApiError } from '@/lib/api'
import { relativeTime } from '@/lib/utils'

const STATUS = {
  generating: {
    Icon: Loader2,
    spin: true,
    accent: 'border-vermillion/40 text-vermillion',
    label: 'rendering',
  },
  done: {
    Icon: CheckCircle2,
    accent: 'border-forest/40 text-forest',
    label: 'ready',
  },
  failed: {
    Icon: AlertCircle,
    accent: 'border-destructive/40 text-destructive',
    label: 'failed',
  },
} as const

export default function ReportsPage() {
  const { data: datasets } = useDatasets()
  const { data: reports, isLoading } = useReports()
  const create = useCreateReport()
  const remove = useDeleteReport()

  const [showForm, setShowForm] = useState(false)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [form, setForm] = useState({
    name: '',
    dataset_id: '',
    includeSummary: true,
    includeKpis: true,
    includeInsights: true,
    includePreview: true,
  })

  async function submit() {
    if (!form.dataset_id) {
      toast.error('Pick a dataset')
      return
    }
    try {
      await create.mutateAsync({
        name: form.name || 'Untitled report',
        dataset_id: form.dataset_id,
        options: {
          include_summary: form.includeSummary,
          include_kpis: form.includeKpis,
          include_insights: form.includeInsights,
          include_preview: form.includePreview,
        },
      })
      toast.success('Report queued — rendering now')
      setShowForm(false)
      setForm({ ...form, name: '' })
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Could not create report')
    }
  }

  async function download(id: string) {
    try {
      const { url } = await api.reports.downloadUrl(id)
      window.open(url, '_blank', 'noopener')
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Download URL failed')
    }
  }

  const datasetsReady = (datasets ?? []).filter((d) => d.eda_status === 'done')
  const deletingReport = reports?.find((r) => r.id === deletingId)

  return (
    <div className="space-y-10">
      {/* Masthead */}
      <header className="border-b border-foreground/20 pb-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <span className="eyebrow">Volume I · Section III</span>
            <h1 className="heading-display mt-2 text-5xl leading-heading sm:text-6xl">
              The <span className="italic text-vermillion">Reports</span>
            </h1>
            <p className="prose-lede mt-3 text-muted-foreground">
              Composed PDFs — executive summary, KPI table, insights, and data preview, ready for
              the boardroom or the inbox.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowForm((v) => !v)}
            className="inline-flex items-center gap-2 border border-foreground bg-foreground px-5 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-background transition-colors hover:bg-vermillion hover:border-vermillion"
          >
            <Plus className="h-3 w-3" />
            {showForm ? 'Hide form' : 'New report'}
          </button>
        </div>
      </header>

      {/* Compose form */}
      {showForm && (
        <motion.section
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          className="border border-foreground/20 bg-paper-soft p-6"
        >
          <h2 className="eyebrow mb-3">New report</h2>

          <div className="space-y-4">
            <Field label="Report title">
              <input
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="Q2 sales review"
                className={fieldClass}
              />
            </Field>

            <Field label="Dataset">
              <select
                value={form.dataset_id}
                onChange={(e) => setForm({ ...form, dataset_id: e.target.value })}
                className={`${fieldClass} appearance-none`}
              >
                <option value="">Choose a dataset…</option>
                {datasetsReady.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </Field>

            <div>
              <span className="eyebrow block">Sections to include</span>
              <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
                {(['includeSummary', 'includeKpis', 'includeInsights', 'includePreview'] as const).map(
                  (key) => {
                    const label = {
                      includeSummary: 'Summary',
                      includeKpis: 'KPIs',
                      includeInsights: 'Insights',
                      includePreview: 'Preview',
                    }[key]
                    return (
                      <label
                        key={key}
                        className="inline-flex cursor-pointer items-center gap-2 border border-foreground/20 bg-paper-card px-3 py-2 font-mono text-[10px] uppercase tracking-[0.18em] hover:border-foreground"
                      >
                        <input
                          type="checkbox"
                          checked={form[key]}
                          onChange={(e) => setForm({ ...form, [key]: e.target.checked })}
                          className="h-3 w-3 accent-vermillion"
                        />
                        {label}
                      </label>
                    )
                  },
                )}
              </div>
            </div>
          </div>

          <div className="mt-6 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="border border-foreground/20 bg-transparent px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] transition-colors hover:bg-paper-card"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={submit}
              disabled={create.isPending}
              className="inline-flex items-center gap-2 border border-foreground bg-foreground px-5 py-2 font-mono text-[10px] uppercase tracking-[0.18em] text-background transition-colors hover:bg-vermillion hover:border-vermillion disabled:opacity-40"
            >
              {create.isPending ? <Loader2 className="h-3 w-3 animate-spin" /> : <Plus className="h-3 w-3" />}
              Generate report
            </button>
          </div>
        </motion.section>
      )}

      {/* List */}
      {isLoading ? (
        <div className="space-y-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-20 animate-pulse border border-foreground/10 bg-paper-soft" />
          ))}
        </div>
      ) : !reports?.length ? (
        <div className="relative border border-dashed border-foreground/30 bg-paper-soft p-12 text-center">
          <div className="grain pointer-events-none absolute inset-0 opacity-30" />
          <FileText className="mx-auto h-10 w-10 text-foreground/30" />
          <h2
            className="heading-section mt-4 text-3xl"
          >
            No reports yet
          </h2>
          <p className="mx-auto mt-2 max-w-md font-serif text-sm italic text-muted-foreground">
            Compose your first report above.
          </p>
        </div>
      ) : (
        <ol className="divide-y divide-foreground/15 border-y border-foreground/15">
          {reports.map((r, i) => {
            const s = STATUS[r.status]
            const Icon = s.Icon
            return (
              <li
                key={r.id}
                className="flex flex-wrap items-center gap-4 py-4 transition-colors hover:bg-paper-soft"
              >
                <span
                  className="hidden w-12 shrink-0 font-serif text-2xl italic text-vermillion/60 sm:block"
                >
                  {String(i + 1).padStart(2, '0')}
                </span>

                <div className="min-w-0 flex-1">
                  <h3
                    className="heading-display truncate text-xl leading-tight tracking-tightest"
                  >
                    {r.name}
                  </h3>
                  <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
                    {relativeTime(r.created_at)}
                    {r.completed_at && r.status === 'done' && (
                      <span>
                        {' '}
                        · rendered in{' '}
                        {(new Date(r.completed_at).getTime() - new Date(r.created_at).getTime()) /
                          1000}
                        s
                      </span>
                    )}
                    {r.error && (
                      <span className="ml-2 text-destructive">· {r.error.slice(0, 60)}</span>
                    )}
                  </p>
                </div>

                <span
                  className={`inline-flex items-center gap-1.5 border px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.18em] ${s.accent}`}
                >
                  <Icon className={`h-3 w-3 ${'spin' in s && s.spin ? 'animate-spin' : ''}`} />
                  {s.label}
                </span>

                <div className="flex items-center gap-2">
                  {r.status === 'done' && (
                    <button
                      type="button"
                      onClick={() => download(r.id)}
                      className="inline-flex items-center gap-1.5 border border-vermillion px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-vermillion transition-colors hover:bg-vermillion hover:text-paper-card"
                    >
                      <Download className="h-3 w-3" />
                      Download
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setDeletingId(r.id)}
                    aria-label={`Delete report ${r.name}`}
                    className="grid h-8 w-8 place-items-center border border-foreground/20 text-muted-foreground transition-colors hover:border-destructive hover:bg-destructive hover:text-white"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              </li>
            )
          })}
        </ol>
      )}

      <DeleteDialog
        open={deletingId !== null}
        onClose={() => setDeletingId(null)}
        pending={remove.isPending}
        title={`Delete "${deletingReport?.name ?? 'this report'}"?`}
        description="The generated PDF and all report data will be permanently removed."
        onConfirm={() => {
          if (!deletingId) return
          remove.mutate(deletingId, {
            onSuccess: () => {
              toast.success('Deleted')
              setDeletingId(null)
            },
            onError: (e) => {
              toast.error(e instanceof ApiError ? e.message : 'Delete failed')
              setDeletingId(null)
            },
          })
        }}
      />
    </div>
  )
}

const fieldClass =
  'h-11 w-full rounded-none border-0 border-b-2 border-foreground/30 bg-transparent px-0 text-sm shadow-none focus:border-vermillion focus:outline-none focus:ring-0'

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="eyebrow">{label}</span>
      <div className="mt-1">{children}</div>
    </label>
  )
}
