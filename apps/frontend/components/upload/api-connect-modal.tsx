'use client'

import { useState } from 'react'
import { CheckCircle2, Loader2, X } from 'lucide-react'
import { toast } from 'sonner'

import { Dialog, DialogContent } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { api, ApiError } from '@/lib/api'

interface Props {
  open: boolean
  onClose: () => void
  onCreated?: (datasetId: string) => void
}

export function ApiConnectModal({ open, onClose, onCreated }: Props) {
  const [form, setForm] = useState({
    name: '',
    url: '',
    method: 'GET',
    auth_token: '',
    headers: '',
  })
  const [tested, setTested] = useState<{ ok: boolean; message: string } | null>(null)
  const [busy, setBusy] = useState(false)

  function update<K extends keyof typeof form>(key: K, value: (typeof form)[K]) {
    setForm((f) => ({ ...f, [key]: value }))
    setTested(null)
  }

  function parsedHeaders(): Record<string, string> | undefined {
    if (!form.headers.trim()) return undefined
    try {
      const parsed = JSON.parse(form.headers)
      return typeof parsed === 'object' && parsed ? (parsed as Record<string, string>) : undefined
    } catch {
      return undefined
    }
  }

  async function test() {
    setBusy(true)
    try {
      const res = await api.datasets.testApi({
        name: form.name || form.url,
        url: form.url,
        method: form.method,
        headers: parsedHeaders(),
        auth_token: form.auth_token || undefined,
      })
      setTested(res)
      if (res.ok) toast.success(res.message)
      else toast.error(res.message)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Endpoint test failed')
    } finally {
      setBusy(false)
    }
  }

  async function connect() {
    setBusy(true)
    try {
      const res = await api.datasets.connectApi({
        name: form.name || form.url,
        url: form.url,
        method: form.method,
        headers: parsedHeaders(),
        auth_token: form.auth_token || undefined,
      })
      toast.success('Connected — analysis started')
      onCreated?.(res.dataset_id)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Connection failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="max-w-lg gap-0 border-foreground bg-paper-card p-0 shadow-[6px_6px_0_#0a0a0a]">
        <header className="flex items-start justify-between border-b border-foreground/20 px-6 py-5">
          <div>
            <span className="eyebrow">New connection · REST API</span>
            <h2
              className="mt-1 font-serif text-2xl font-light italic leading-tight tracking-tightest"
              style={{ fontVariationSettings: '"opsz" 144' }}
            >
              Connect an <span className="text-vermillion">API</span> source
            </h2>
          </div>
          <button onClick={onClose} className="text-muted-foreground hover:text-foreground" aria-label="Close">
            <X className="h-4 w-4" />
          </button>
        </header>

        <div className="space-y-5 px-6 py-6">
          <Field label="Connection name">
            <Input
              placeholder="Hubspot deals"
              value={form.name}
              onChange={(e) => update('name', e.target.value)}
              className={fieldClass}
            />
          </Field>

          <div className="grid grid-cols-4 gap-3">
            <Field label="Method">
              <select
                value={form.method}
                onChange={(e) => update('method', e.target.value)}
                className={`${fieldClass} appearance-none`}
              >
                <option>GET</option>
                <option>POST</option>
              </select>
            </Field>
            <div className="col-span-3">
              <Field label="URL">
                <Input
                  placeholder="https://api.example.com/v1/items"
                  value={form.url}
                  onChange={(e) => update('url', e.target.value)}
                  className={fieldClass}
                />
              </Field>
            </div>
          </div>

          <Field label="Bearer token (optional)">
            <Input
              type="password"
              placeholder="Empty if endpoint is public"
              value={form.auth_token}
              onChange={(e) => update('auth_token', e.target.value)}
              className={fieldClass}
            />
          </Field>

          <Field label="Custom headers — JSON (optional)">
            <textarea
              placeholder='{"X-Tenant": "acme"}'
              value={form.headers}
              onChange={(e) => update('headers', e.target.value)}
              rows={3}
              className="block w-full rounded-none border-0 border-b-2 border-foreground/30 bg-transparent px-0 py-2 font-mono text-xs text-foreground shadow-none focus-visible:border-vermillion focus-visible:outline-none focus-visible:ring-0"
            />
          </Field>

          {tested && (
            <div
              className={`border-l-2 px-3 py-2 font-mono text-xs ${
                tested.ok ? 'border-forest text-forest' : 'border-destructive text-destructive'
              }`}
            >
              {tested.ok ? '✓ ' : '✗ '}
              {tested.message}
            </div>
          )}
        </div>

        <footer className="flex items-center justify-between border-t border-foreground/20 bg-paper px-6 py-4">
          <button
            type="button"
            onClick={test}
            disabled={busy || !form.url}
            className="inline-flex items-center gap-2 border border-foreground bg-transparent px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] hover:bg-foreground hover:text-background disabled:opacity-40"
          >
            {busy ? <Loader2 className="h-3 w-3 animate-spin" /> : <CheckCircle2 className="h-3 w-3" />}
            Test endpoint
          </button>
          <button
            type="button"
            onClick={connect}
            disabled={busy || !tested?.ok}
            className="inline-flex items-center gap-2 border border-foreground bg-foreground px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] text-background hover:bg-vermillion hover:border-vermillion disabled:opacity-40"
          >
            {busy && <Loader2 className="h-3 w-3 animate-spin" />}
            Connect →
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
