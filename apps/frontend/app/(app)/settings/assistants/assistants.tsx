'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Copy } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

import { Block, PageHead, ROWS } from '@/components/settings/parts'
import { action } from '@/components/shared/action'
import { CopyField } from '@/components/shared/copy-field'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import { focusField, FormError, readForm, SubmitButton, TextField } from '@/components/shared/form-field'
import { LoadError } from '@/components/shared/load-error'
import { NeedsAccount } from '@/components/shared/needs-account'
import { useCurrentUser } from '@/hooks/use-current-user'
import { useWorkspace } from '@/hooks/use-workspace'
import { api, API_URL, ApiError } from '@/lib/api'
import { relativeTime } from '@/lib/utils'

type Key = Awaited<ReturnType<typeof api.apiKeys.list>>[number]
type NewKey = { name: string; plaintext: string }

const KEYS = ['api-keys']
const sentence = (e: unknown) => (e instanceof ApiError ? e.message : 'That did not work. Try again.')

export function Assistants() {
  const [made, setMade] = useState<NewKey | null>(null)
  const { isGuest } = useCurrentUser()
  return (
    <div className="space-y-14">
      <PageHead title="Claude and MCP">
        InsightFlow is an MCP server. Claude, or any client that speaks MCP over HTTP, can read your Brief, ask questions and
        run investigations. It gets the same checks and receipts you do, and it cannot change your data.
      </PageHead>
      {isGuest ? (
        <Block title="1. Create a key"><NeedsAccount to="make an API key" /></Block>
      ) : (
        <Create made={made} onMade={setMade} />
      )}
      <Setup plaintext={made?.plaintext} />
      {!isGuest && <Keys />}
    </div>
  )
}

function Create({ made, onMade }: { made: NewKey | null; onMade: (key: NewKey | null) => void }) {
  const qc = useQueryClient()
  const { current } = useWorkspace()
  const [wrong, setWrong] = useState<string | null>(null)
  const create = useMutation({
    mutationFn: (name: string) => api.apiKeys.create({ name }),
    onSuccess: (key) => {
      onMade({ name: key.name, plaintext: key.plaintext })
      qc.invalidateQueries({ queryKey: KEYS })
    },
  })

  // The key takes the place of the form, so the keyboard and the screen reader go with it.
  const title = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (made) title.current?.focus()
  }, [made])

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const name = readForm(e.currentTarget).name.trim()
    setWrong(name ? null : 'Give the key a name, so you can tell later what uses it.')
    if (name) create.mutate(name)
    else focusField(e.currentTarget, 'name')
  }

  return (
    <Block
      title="1. Create a key"
      note={current ? `It opens ${current.name}, with the same rights you have there.` : 'It has the same rights you have.'}
    >
      {made ? (
        <div className="max-w-xl border border-ink bg-paper-card p-5 shadow-[4px_4px_0_#0A0A0A]">
          <h3 ref={title} tabIndex={-1} className="break-words font-semibold focus:outline-none">Copy the key for {made.name} now</h3>
          <p className="mb-3 mt-1 text-ink-mute">It is shown only this once. It is already filled in below.</p>
          <CopyField value={made.plaintext} label={`Key for ${made.name}`} />
          <button type="button" onClick={() => onMade(null)} className={action('quiet', 'mt-3')}>I have saved it</button>
        </div>
      ) : (
        <form onSubmit={submit} noValidate className="max-w-md space-y-4">
          <TextField label="Name" name="name" placeholder="Claude Code" autoFocus={create.isSuccess} autoComplete="off" maxLength={100} required error={wrong} />
          <FormError>{create.error ? sentence(create.error) : null}</FormError>
          <SubmitButton pending={create.isPending} busy="Creating…">Create key</SubmitButton>
        </form>
      )}
    </Block>
  )
}

function Setup({ plaintext }: { plaintext?: string }) {
  const [copied, setCopied] = useState(false)
  const settings = JSON.stringify(
    {
      mcpServers: {
        insightflow: {
          type: 'http',
          url: `${API_URL}/api/mcp`,
          headers: { Authorization: `Bearer ${plaintext ?? 'YOUR_API_KEY'}` },
        },
      },
    },
    null,
    2,
  )

  async function copy() {
    try {
      await navigator.clipboard.writeText(settings)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      toast.error('Your browser did not allow copying. Select the text and copy it by hand.')
    }
  }

  return (
    <Block title="2. Add it to the assistant" note="Paste this into the assistant’s MCP settings.">
      <pre
        tabIndex={0}
        aria-label="MCP settings"
        className="overflow-x-auto border border-ink bg-ink p-5 font-mono text-xs leading-relaxed text-paper focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
      >
        {settings}
      </pre>
      <button type="button" onClick={copy} className={action('small', 'mt-3')}>
        {copied ? <Check className="h-3.5 w-3.5" aria-hidden /> : <Copy className="h-3.5 w-3.5" aria-hidden />}
        {copied ? 'Copied' : 'Copy the settings'}
      </button>
    </Block>
  )
}

function Keys() {
  const { data, isLoading, isError, refetch } = useQuery({ queryKey: KEYS, queryFn: api.apiKeys.list })
  const live = (data ?? []).filter((k) => !k.revoked_at)
  return (
    <Block title="Your keys">
      {isLoading ? (
        <div className="h-[4.5rem] animate-pulse bg-ink/10" aria-busy="true" aria-label="Loading your keys" />
      ) : isError ? (
        <LoadError what="your keys" onRetry={() => refetch()} />
      ) : live.length === 0 ? (
        <p className="text-ink-mute">You have no keys yet. The first one you create shows up here.</p>
      ) : (
        <ul className={ROWS}>{live.map((k) => <Row key={k.id} apiKey={k} />)}</ul>
      )}
    </Block>
  )
}

function Row({ apiKey }: { apiKey: Key }) {
  const qc = useQueryClient()
  const [asking, setAsking] = useState(false)
  const revoke = useMutation({
    mutationFn: () => api.apiKeys.delete(apiKey.id),
    onSuccess: () => {
      setAsking(false)
      toast.success(`${apiKey.name} no longer has access`)
      qc.invalidateQueries({ queryKey: KEYS })
    },
    onError: (e) => toast.error(sentence(e)),
  })
  return (
    <li className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-ink/20 py-4">
      <div className="min-w-0 flex-1 basis-56">
        <p className="break-words font-medium">{apiKey.name}</p>
        <p className="text-sm text-ink-mute">
          Starts with <span className="font-mono text-xs">{apiKey.prefix}</span>
          {apiKey.workspace && `, for ${apiKey.workspace}`}, {apiKey.last_used_at ? `last used ${relativeTime(apiKey.last_used_at)}` : 'never used'}
        </p>
      </div>
      <button type="button" onClick={() => setAsking(true)} aria-label={`Revoke ${apiKey.name}`} className={action('quiet')}>Revoke</button>
      <DeleteDialog
        open={asking}
        onClose={() => setAsking(false)}
        onConfirm={() => revoke.mutate()}
        pending={revoke.isPending}
        title={`Revoke ${apiKey.name}?`}
        description="Anything using this key stops working now. This cannot be undone, but you can create a new key."
        confirm="Revoke key"
      />
    </li>
  )
}
