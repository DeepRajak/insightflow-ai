'use client'

import { useState } from 'react'
import { CheckCircle2, Loader2, X } from 'lucide-react'
import { toast } from 'sonner'

import { Dialog, DialogContent } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { api, ApiError } from '@/lib/api'

interface Props {
  source: 'postgres' | 'mysql'
  open: boolean
  onClose: () => void
  onCreated?: (datasetId: string) => void
}

const DEFAULT_PORTS = { postgres: 5432, mysql: 3306 }

export function DatabaseConnectModal({ source, open, onClose, onCreated }: Props) {
  const [form, setForm] = useState({
    name: '',
    host: '',
    port: DEFAULT_PORTS[source],
    database: '',
    username: '',
    password: '',
    table: '',
  })
  const [tested, setTested] = useState<{ ok: boolean; message: string; tables?: string[] | null } | null>(null)
  const [testing, setTesting] = useState(false)
  const [connecting, setConnecting] = useState(false)

  function update<K extends keyof typeof form>(key: K, value: (typeof form)[K]) {
    setForm((f) => ({ ...f, [key]: value }))
    setTested(null)
  }

  async function test() {
    setTesting(true)
    try {
      const res = await api.datasets.testDatabase({ ...form, source_type: source })
      setTested(res)
      if (res.ok) toast.success(res.message)
      else toast.error(res.message)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Connection test failed')
    } finally {
      setTesting(false)
    }
  }

  async function connect() {
    if (!form.table) {
      toast.error('Choose a table to ingest')
      return
    }
    setConnecting(true)
    try {
      const res = await api.datasets.connectDatabase({ ...form, source_type: source })
      toast.success('Connected — analysis started')
      onCreated?.(res.dataset_id)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Connection failed')
    } finally {
      setConnecting(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg gap-0 border-foreground bg-paper-card p-0 shadow-[6px_6px_0_#0a0a0a]">
        {/* Masthead */}
        <header className="flex items-start justify-between border-b border-foreground/20 px-6 py-5">
          <div>
            <span className="eyebrow">New connection · {source}</span>
            <h2
              className="mt-1 font-serif text-2xl font-light italic leading-tight tracking-tightest"
              style={{ fontVariationSettings: '"opsz" 144' }}
            >
              Connect a <span className="text-vermillion">{source}</span> source
            </h2>
          </div>
          <button onClick={onClose} className="text-muted-foreground hover:text-foreground" aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </header>

        {/* Form */}
        <div className="space-y-5 px-6 py-6">
          <Field label="Connection name">
            <Input
              placeholder="Production OLTP"
              value={form.name}
              onChange={(e) => update('name', e.target.value)}
              className={fieldClass}
            />
          </Field>

          <div className="grid grid-cols-3 gap-3">
            <div className="col-span-2">
              <Field label="Host">
                <Input
                  placeholder="db.example.com"
                  value={form.host}
                  onChange={(e) => update('host', e.target.value)}
                  className={fieldClass}
                />
              </Field>
            </div>
            <Field label="Port">
              <Input
                type="number"
                value={form.port}
                onChange={(e) => update('port', Number(e.target.value) || DEFAULT_PORTS[source])}
                className={fieldClass}
              />
            </Field>
          </div>

          <Field label="Database">
            <Input
              placeholder="my_database"
              value={form.database}
              onChange={(e) => update('database', e.target.value)}
              className={fieldClass}
            />
          </Field>

          <div className="grid grid-cols-2 gap-3">
            <Field label="Username">
              <Input
                value={form.username}
                onChange={(e) => update('username', e.target.value)}
                autoComplete="off"
                className={fieldClass}
              />
            </Field>
            <Field label="Password">
              <Input
                type="password"
                value={form.password}
                onChange={(e) => update('password', e.target.value)}
                autoComplete="new-password"
                className={fieldClass}
              />
            </Field>
          </div>

          <Field label="Table">
            {tested?.tables?.length ? (
              <select
                value={form.table}
                onChange={(e) => update('table', e.target.value)}
                className={`${fieldClass} appearance-none`}
              >
                <option value="">Select a table…</option>
                {tested.tables.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            ) : (
              <Input
                placeholder="public.orders"
                value={form.table}
                onChange={(e) => update('table', e.target.value)}
                className={fieldClass}
              />
            )}
          </Field>

          {tested && (
            <div
              className={`border-l-2 px-3 py-2 font-mono text-xs ${
                tested.ok ? 'border-forest text-forest' : 'border-destructive text-destructive'
              }`}
            >
              {tested.ok ? '✓ ' : '✗ '}
              {tested.message}
              {tested.tables?.length ? ` · ${tested.tables.length} tables found` : ''}
            </div>
          )}
        </div>

        {/* Actions */}
        <footer className="flex items-center justify-between border-t border-foreground/20 bg-paper px-6 py-4">
          <button
            type="button"
            onClick={test}
            disabled={testing || !form.host || !form.database}
            className="inline-flex items-center gap-2 border border-foreground bg-transparent px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] hover:bg-foreground hover:text-background disabled:opacity-40"
          >
            {testing ? <Loader2 className="h-3 w-3 animate-spin" /> : <CheckCircle2 className="h-3 w-3" />}
            {testing ? 'Testing…' : 'Test connection'}
          </button>

          <button
            type="button"
            onClick={connect}
            disabled={connecting || !tested?.ok}
            className="inline-flex items-center gap-2 border border-foreground bg-foreground px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] text-background hover:bg-vermillion hover:border-vermillion disabled:opacity-40"
          >
            {connecting && <Loader2 className="h-3 w-3 animate-spin" />}
            {connecting ? 'Connecting…' : 'Connect →'}
          </button>
        </footer>
      </DialogContent>
    </Dialog>
  )
}

const fieldClass =
  'h-11 rounded-none border-0 border-b-2 border-foreground/30 bg-transparent px-0 text-sm shadow-none focus-visible:border-vermillion focus-visible:ring-0'

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="eyebrow">{label}</span>
      <div className="mt-1">{children}</div>
    </label>
  )
}
