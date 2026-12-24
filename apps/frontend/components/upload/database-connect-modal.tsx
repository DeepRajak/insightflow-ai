'use client'

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { toast } from 'sonner'

import { FIELD, PANEL } from '@/components/shared/field'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { problemText } from '@/hooks/use-datasets'
import { api } from '@/lib/api'
import { Field, NO_FILL, Outcome, SECRET } from './connect-form'

const PORT = { postgres: '5432', mysql: '3306' }

/** Test the connection first, then choose one of its tables. `children` is the button that opens it. */
export function DatabaseConnectModal({ source, onCreated, children }: {
  source: 'postgres' | 'mysql'; onCreated: (datasetId: string) => void; children: ReactNode
}) {
  const [open, setOpen] = useState(false)
  const [server, setServer] = useState({ host: '', port: PORT[source], database: '', username: '', password: '' })
  const [table, setTable] = useState('')
  const [name, setName] = useState('')
  /** Null until these connection details have been tested. */
  const [tables, setTables] = useState<string[] | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const latest = useRef(server)
  const step = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (tables) step.current?.querySelector<HTMLElement>('select, input')?.focus()
  }, [tables])

  const change = (key: keyof typeof server) => (e: { target: { value: string } }) => {
    latest.current = { ...latest.current, [key]: e.target.value }
    setServer(latest.current)
    setTables(null)
    setTable('')
    setProblem(null)
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setProblem(null)
    const body = {
      ...server, port: Number(server.port) || Number(PORT[source]), source_type: source, table,
      name: name.trim() || table || server.database,
    }
    try {
      if (tables) {
        const made = await api.datasets.connectDatabase(body)
        toast.success('Connected. Reading the data now.')
        setOpen(false)
        onCreated(made.dataset_id)
      } else {
        const test = await api.datasets.testDatabase(body)
        // Edited while it was being tested: this answer is about something else.
        if (latest.current !== server) return
        if (test.ok) setTables(test.tables ?? [])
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
          <DialogTitle className="heading-display text-3xl">Connect {source === 'postgres' ? 'PostgreSQL' : 'MySQL'}</DialogTitle>
          <DialogDescription className="text-base text-ink-mute">
            InsightFlow only reads, so a login that can only read is enough. The database has to be reachable from the internet.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="grid grid-cols-[1fr_6rem] gap-4">
            <Field label="Host">
              {(ids) => <input {...ids} {...NO_FILL} required value={server.host} onChange={change('host')} placeholder="db.example.com" className={FIELD} />}
            </Field>
            <Field label="Port">
              {(ids) => <input {...ids} {...NO_FILL} required inputMode="numeric" pattern="[0-9]{1,5}" title="A number, such as 5432" value={server.port} onChange={change('port')} className={FIELD} />}
            </Field>
          </div>
          <Field label="Database">
            {(ids) => <input {...ids} {...NO_FILL} required value={server.database} onChange={change('database')} className={FIELD} />}
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Database user">
              {(ids) => <input {...ids} {...NO_FILL} name="database-user" required value={server.username} onChange={change('username')} className={FIELD} />}
            </Field>
            <Field label="Database password">
              {(ids) => <input {...ids} {...SECRET} name="database-secret" value={server.password} onChange={change('password')} className={FIELD} />}
            </Field>
          </div>

          {tables && (
            <div ref={step} className="grid gap-4 border-t border-ink/20 pt-4 sm:grid-cols-2">
              <Field label="Table" hint={tables.length ? undefined : 'No tables were listed for this login. Type a name if you know one.'}>
                {(ids) =>
                  tables.length ? (
                    <select {...ids} required value={table} onChange={(e) => setTable(e.target.value)} className={FIELD}>
                      <option value="">Choose a table</option>
                      {tables.map((t) => <option key={t} value={t}>{t}</option>)}
                    </select>
                  ) : (
                    <input {...ids} {...NO_FILL} required value={table} onChange={(e) => setTable(e.target.value)} className={FIELD} />
                  )
                }
              </Field>
              <Field label="Name it" optional hint="Empty uses the table's name.">
                {(ids) => <input {...ids} maxLength={255} value={name} onChange={(e) => setName(e.target.value)} className={FIELD} />}
              </Field>
            </div>
          )}

          <Outcome
            busy={busy}
            problem={problem}
            passed={tables && `The connection works. ${tables.length === 1 ? 'One table' : `${tables.length} tables`} found.`}
            label={tables ? (busy ? 'Connecting…' : 'Load this table') : busy ? 'Testing…' : 'Test the connection'}
          />
        </form>
      </DialogContent>
    </Dialog>
  )
}
