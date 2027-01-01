'use client'

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { toast } from 'sonner'

import { FIELD, PANEL } from '@/components/shared/field'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { problemText } from '@/hooks/use-datasets'
import { api } from '@/lib/api'
import { cn } from '@/lib/utils'
import { Field, NO_FILL, Outcome, SECRET } from './connect-form'

/** The headers to send, or null when the text is not an object of texts. */
function readHeaders(text: string): Record<string, string> | null {
  if (!text.trim()) return {}
  try {
    const made: unknown = JSON.parse(text)
    const fine = typeof made === 'object' && made !== null && !Array.isArray(made)
      && Object.values(made).every((v) => typeof v === 'string')
    return fine ? (made as Record<string, string>) : null
  } catch {
    return null
  }
}

/** Test the address first, then load it. `children` is the button that opens it. */
export function ApiConnectModal({ onCreated, children }: { onCreated: (datasetId: string) => void; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const [source, setSource] = useState({ url: '', method: 'GET', auth_token: '', headers: '', records_path: '' })
  const [name, setName] = useState('')
  /** What the test found. Null until this address has been tested. */
  const [works, setWorks] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [badHeaders, setBadHeaders] = useState(false)
  /** The settings most addresses do not need. */
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const latest = useRef(source)
  const step = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (works) step.current?.querySelector('input')?.focus()
  }, [works])

  const change = (key: keyof typeof source) => (e: { target: { value: string } }) => {
    latest.current = { ...latest.current, [key]: e.target.value }
    setSource(latest.current)
    setWorks(null)
    setProblem(null)
    if (key === 'headers') setBadHeaders(false)
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    const headers = readHeaders(source.headers)
    setBadHeaders(!headers)
    if (!headers) {
      setMore(true)
      return
    }
    setBusy(true)
    setProblem(null)
    const body = {
      name: (name.trim() || source.url).slice(0, 255), url: source.url, method: source.method,
      headers: Object.keys(headers).length ? headers : undefined,
      auth_token: source.auth_token || undefined,
      records_path: source.records_path.trim() || undefined,
    }
    try {
      if (works) {
        const made = await api.datasets.connectApi(body)
        toast.success('Connected. Reading the data now.')
        setOpen(false)
        onCreated(made.dataset_id)
      } else {
        const test = await api.datasets.testApi(body)
        // Edited while it was being tested: this answer is about something else.
        if (latest.current !== source) return
        if (test.ok) setWorks(test.message.replace(/^Connection OK\.\s*/, '') || 'There are records in it.')
        else setProblem(test.message)
      }
    } catch (err) {
      setProblem(problemText(err, 'The server could not do that. Try again.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent className={PANEL}>
        <DialogHeader>
          <DialogTitle className="heading-display text-3xl">Connect a web address</DialogTitle>
          <DialogDescription className="text-base text-ink-mute">
            It reads JSON or CSV, and looks at the address again once a day, the next time the site is in use. You can change
            how often afterwards.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <Field
            label="Address"
            hint="For a Google Sheet: in the sheet choose File, Share, Publish to web, pick Comma-separated values (.csv), and paste the link it gives. Anyone with that link can read the sheet."
          >
            {(ids) => <input {...ids} {...NO_FILL} type="url" required value={source.url} onChange={change('url')} placeholder="https://docs.google.com/spreadsheets/d/e/…/pub?output=csv" className={FIELD} />}
          </Field>

          <details open={more} onToggle={(e) => setMore(e.currentTarget.open)} className="border-t border-ink/20">
            <summary className="min-h-11 w-fit cursor-pointer py-2.5 text-sm font-medium underline decoration-ink/30 underline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink">
              It needs a token, a header or a path
            </summary>
            <div className="space-y-4 pb-2 pt-2">
              <Field label="Bearer token" optional>
                {(ids) => <input {...ids} {...SECRET} name="bearer-token" value={source.auth_token} onChange={change('auth_token')} className={FIELD} />}
              </Field>
              <Field
                label="Extra headers, as JSON"
                optional
                error={badHeaders ? 'This is not a JSON object of texts. It should look like {"X-Tenant": "acme"}.' : null}
              >
                {(ids) => (
                  <textarea
                    {...ids} {...NO_FILL} rows={2} value={source.headers} onChange={change('headers')}
                    onBlur={() => setBadHeaders(!readHeaders(source.headers))}
                    placeholder='{"X-Tenant": "acme"}'
                    className={cn(FIELD, 'font-mono sm:text-xs')}
                  />
                )}
              </Field>
              <Field label="Path to the records" optional hint="Only for JSON, when the list sits deeper in the answer, for example data.items.">
                {(ids) => <input {...ids} {...NO_FILL} value={source.records_path} onChange={change('records_path')} placeholder="data.items" className={cn(FIELD, 'font-mono sm:text-xs')} />}
              </Field>
              <Field label="Method">
                {(ids) => (
                  <select {...ids} value={source.method} onChange={change('method')} className={FIELD}>
                    <option>GET</option>
                    <option>POST</option>
                  </select>
                )}
              </Field>
            </div>
          </details>

          {works && (
            <div ref={step} className="border-t border-ink/20 pt-4">
              <Field label="Name it" optional hint="Empty uses the address.">
                {(ids) => <input {...ids} maxLength={255} value={name} onChange={(e) => setName(e.target.value)} className={FIELD} />}
              </Field>
            </div>
          )}

          <Outcome
            busy={busy}
            problem={problem}
            passed={works && `The address works. ${works}`}
            label={works ? (busy ? 'Connecting…' : 'Load these records') : busy ? 'Testing…' : 'Test the address'}
          />
        </form>
      </DialogContent>
    </Dialog>
  )
}
