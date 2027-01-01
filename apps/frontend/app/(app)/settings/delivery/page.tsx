'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'

import { FormError } from '@/components/brief/form-error'
import { AdminsOnly, Block, PageHead, ROWS } from '@/components/settings/parts'
import { action } from '@/components/shared/action'
import { CopyField } from '@/components/shared/copy-field'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import { FIELD } from '@/components/shared/field'
import { LoadError } from '@/components/shared/load-error'
import { NeedsAccount } from '@/components/shared/needs-account'
import { useCurrentUser } from '@/hooks/use-current-user'
import { problemText } from '@/hooks/use-datasets'
import { useWorkspace } from '@/hooks/use-workspace'
import { api, type DeliveryChannel } from '@/lib/api'
import { cn, relativeTime } from '@/lib/utils'

const KIND = { slack: 'Slack', email: 'Email', webhook: 'Webhook' } as const
const failed = (e: unknown) => toast.error(problemText(e, 'That did not work. Try again.'))

export default function DeliveryPage() {
  const { canManage, current } = useWorkspace()
  return (
    <div className="space-y-14">
      <PageHead title="Delivery">The Brief comes to you: what changed, how the goals are going, and a link to the evidence.</PageHead>
      {canManage ? <Channels /> : current ? <AdminsOnly what="Delivery" /> : <Loading />}
    </div>
  )
}

const Loading = () => (
  <div className="h-64 animate-pulse bg-ink/10 motion-reduce:animate-none" aria-busy="true" aria-label="Loading deliveries" />
)

function Channels() {
  const { isGuest } = useCurrentUser()
  const { data, isError, refetch } = useQuery({ queryKey: ['delivery'], queryFn: api.delivery.list })
  if (!data) return isError ? <LoadError what="your deliveries" onRetry={() => refetch()} /> : <Loading />
  const failing = data.channels.filter((c) => c.last_error)
  const order = [...failing, ...data.channels.filter((c) => !c.last_error)]
  return (
    <>
      {order.length > 0 && (
        <Block
          title="Set up"
          note={
            <>
              {failing.length > 0 && (
                <p className="mb-2 font-medium text-ink">
                  {failing.length === 1 ? 'One delivery is not arriving.' : `${failing.length} deliveries are not arriving.`}
                </p>
              )}
              The server sleeps while nobody uses the site. A delivery that is due goes out the next time the site is in use.
            </>
          }
        >
          <ul className={ROWS}>{order.map((c) => <Channel key={c.id} channel={c} />)}</ul>
        </Block>
      )}
      {isGuest ? (
        <Block title="Add a delivery" note="People get it by email, a channel gets it in Slack, or your own system gets it as data.">
          <NeedsAccount to="have the Brief sent to you" />
        </Block>
      ) : (
        <Add emailReady={data.email_ready} />
      )}
      <Preview />
    </>
  )
}

function Channel({ channel: c }: { channel: DeliveryChannel }) {
  const qc = useQueryClient()
  const [removing, setRemoving] = useState(false)
  const refresh = () => qc.invalidateQueries({ queryKey: ['delivery'] })
  const update = useMutation({
    mutationFn: (body: Parameters<typeof api.delivery.update>[1]) => api.delivery.update(c.id, body),
    onSuccess: refresh,
    onError: failed,
  })
  const test = useMutation({
    mutationFn: () => api.delivery.test(c.id),
    onSuccess: () => toast.success(`Test sent to ${c.label}`),
    onSettled: refresh,
  })
  const remove = useMutation({
    mutationFn: () => api.delivery.remove(c.id),
    onSuccess: () => {
      refresh()
      toast.success('Delivery removed')
    },
    onError: failed,
  })
  // What went wrong with a test is said here, beside the button, and not in a message that fades.
  const problem = test.isError ? problemText(test.error, 'The test could not be sent.') : c.last_error
  const name = `${KIND[c.kind]}, ${c.label}`
  return (
    <li className="border-b border-ink/20 py-5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h3 className={cn('min-w-0 break-words font-medium', !c.active && 'text-ink-mute')}>{name}</h3>
        <p className="text-sm text-ink-mute">
          {!c.active ? 'Paused' : c.last_sent_at ? `Last sent ${relativeTime(c.last_sent_at)}` : 'Not sent yet'}
        </p>
      </div>
      <p className="mt-1 text-sm text-ink-mute">
        {c.cadence === 'daily' ? 'Once a day' : 'Once a week'}, {c.only_news ? 'only when there is something new' : 'even when nothing changed'}
      </p>
      <div role="status">
        {problem && (
          <div className="mt-3 border-l-2 border-ink pl-4">
            <p className="font-medium">{test.isError ? 'The test did not arrive' : 'The last one did not arrive'}</p>
            <p className="mt-0.5 break-words leading-relaxed text-ink-mute">{problem}</p>
          </div>
        )}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2">
        <button type="button" onClick={() => test.mutate()} disabled={test.isPending} aria-label={`Send a test to ${name}`} className={action('small')}>
          {test.isPending ? 'Sending…' : 'Send a test'}
        </button>
        <button type="button" onClick={() => update.mutate({ active: !c.active })} disabled={update.isPending} className={action('quiet')}>
          {c.active ? 'Pause' : 'Turn it on again'}
        </button>
        <button type="button" onClick={() => update.mutate({ cadence: c.cadence === 'daily' ? 'weekly' : 'daily' })} disabled={update.isPending} className={action('quiet')}>
          Make it {c.cadence === 'daily' ? 'weekly' : 'daily'}
        </button>
        <button type="button" onClick={() => setRemoving(true)} aria-label={`Remove ${name}`} className={action('quiet')}>Remove</button>
      </div>
      <DeleteDialog
        open={removing} onClose={() => setRemoving(false)} pending={remove.isPending} confirm="Remove"
        title="Remove this delivery?" description="Nothing more is sent there. You can set it up again."
        onConfirm={() => remove.mutate()}
      />
    </li>
  )
}

const ADDRESS = {
  slack: { label: 'Slack webhook URL', hint: 'In Slack, add the Incoming Webhooks app to a channel and copy the URL it gives you.', placeholder: 'https://hooks.slack.com/services/…' },
  webhook: { label: 'Address to post to', hint: 'We post JSON over HTTPS and sign every request, so your server can tell it is really us.', placeholder: 'https://example.com/hooks/insightflow' },
} as const

function Add({ emailReady }: { emailReady: boolean }) {
  const qc = useQueryClient()
  const [kind, setKind] = useState<DeliveryChannel['kind']>(emailReady ? 'email' : 'slack')
  const [secret, setSecret] = useState<string | null>(null)
  const { data: team, isError: noTeam, refetch } = useQuery({ queryKey: ['team'], queryFn: api.team.get, enabled: kind === 'email' })
  const add = useMutation({
    mutationFn: api.delivery.add,
    onSuccess: (r) => {
      setSecret(r.secret)
      qc.invalidateQueries({ queryKey: ['delivery'] })
      toast.success('Added. Send a test to see it arrive.')
    },
    onError: failed,
  })
  return (
    <Block
      title="Add a delivery"
      note="People get it by email, a channel gets it in Slack, or your own system gets it as data. It goes out when it is due and the site is in use, because the server sleeps in between."
    >
      {!emailReady && (
        <p className="mb-6 border-l-2 border-ink/40 pl-4 leading-relaxed text-ink-mute">
          Email is not set up on this server, so only Slack and webhooks work for now. Whoever runs the server can turn
          it on with a Resend key and a sender address.
        </p>
      )}
      <form
        className="space-y-5"
        onSubmit={(e) => {
          e.preventDefault()
          const form = e.currentTarget
          const data = new FormData(form)
          add.mutate(
            {
              kind,
              cadence: data.get('cadence') as DeliveryChannel['cadence'],
              only_news: data.has('only_news'),
              url: kind === 'email' ? undefined : String(data.get('url')),
              user_ids: data.getAll('user').map(String),
            },
            { onSuccess: () => form.reset() },
          )
        }}
      >
        <fieldset>
          <legend className="text-sm font-medium">Send it by</legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {(['email', 'slack', 'webhook'] as const).map((k) => {
              const off = k === 'email' && !emailReady
              return (
                <label
                  key={k}
                  className={cn(
                    'flex min-h-10 items-center border px-4 py-2 text-sm has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ink',
                    off ? 'cursor-not-allowed border-dashed border-ink/30 text-ink-mute' : 'cursor-pointer',
                    !off && (kind === k ? 'border-ink bg-ink text-paper-card' : 'border-ink/30 hover:border-ink'),
                  )}
                >
                  <input type="radio" name="kind" value={k} checked={kind === k} disabled={off} onChange={() => { setKind(k); setSecret(null) }} className="sr-only" />
                  {KIND[k]}{off && ', not set up'}
                </label>
              )
            })}
          </div>
        </fieldset>
        {kind !== 'email' ? (
          <label key={kind} className="block text-sm font-medium">
            {ADDRESS[kind].label}
            <input name="url" type="url" required pattern="https://.*" title="An address that starts with https://" placeholder={ADDRESS[kind].placeholder} autoComplete="off" className={FIELD} />
            <span className="mt-1.5 block font-normal leading-relaxed text-ink-mute">{ADDRESS[kind].hint}</span>
          </label>
        ) : (
          <fieldset>
            <legend className="text-sm font-medium">To these people</legend>
            <div className="mt-2 border-t border-ink/20">
              {team?.members.map((m) => (
                <label key={m.id} className="flex min-h-11 items-center gap-3 border-b border-ink/20 py-2.5 text-sm">
                  <input type="checkbox" name="user" value={m.id} defaultChecked={m.you} className="h-4 w-4 shrink-0 accent-ink" />
                  <span className="max-w-[60%] shrink-0 truncate">{m.name}</span> <span className="min-w-0 truncate text-ink-mute">{m.email}</span>
                </label>
              ))}
              {!team && (noTeam ? (
                <div className="py-4"><FormError onRetry={() => refetch()}>The list of people did not load.</FormError></div>
              ) : (
                <div className="h-11 animate-pulse bg-ink/5 motion-reduce:animate-none" aria-busy="true" aria-label="Loading the people" />
              ))}
            </div>
          </fieldset>
        )}
        <div className="flex flex-wrap items-end gap-x-8 gap-y-4">
          <label className="block w-44 text-sm font-medium">
            How often
            <select name="cadence" defaultValue="daily" className={FIELD}>
              <option value="daily">Once a day</option>
              <option value="weekly">Once a week</option>
            </select>
          </label>
          <label className="flex min-h-11 items-center gap-3 text-sm">
            <input type="checkbox" name="only_news" defaultChecked className="h-4 w-4 accent-ink" />
            Stay quiet when nothing is new
          </label>
        </div>
        <button type="submit" disabled={add.isPending || (kind === 'email' && !team)} className={action('primary')}>
          {add.isPending ? 'Adding…' : 'Add delivery'}
        </button>
      </form>
      <div role="status">
        {secret && (
          <div className="mt-6 border border-ink bg-paper-card p-5 shadow-[4px_4px_0_#0A0A0A]">
            <p className="mb-3 font-medium">Keep this signing secret. It is shown only once.</p>
            <CopyField value={secret} label="Signing secret" />
            <p className="mt-3 text-sm leading-relaxed text-ink-mute">
              Each request carries <code className="break-all font-mono text-xs">X-InsightFlow-Signature: t=time,v1=signature</code>. The
              signature is the HMAC-SHA256 of the time, a full stop and the raw body.
            </p>
          </div>
        )}
      </div>
    </Block>
  )
}

function Preview() {
  // Not kept after leaving the page: "now" would show a text from before.
  const { data, isFetching, isError, refetch } = useQuery({ queryKey: ['delivery-preview'], queryFn: api.delivery.preview, enabled: false, gcTime: 0 })
  return (
    <Block title="What would go out now" note="Made from today's Brief. Nothing is sent.">
      {data ? (
        <div className="border border-ink bg-paper-card p-6 shadow-[6px_6px_0_#0A0A0A]">
          <p className="break-words font-semibold">{data.subject}</p>
          <pre className="mt-4 whitespace-pre-wrap break-words font-sans text-sm leading-relaxed">{data.text}</pre>
        </div>
      ) : isError && !isFetching ? (
        <FormError onRetry={() => refetch()}>The preview could not be made.</FormError>
      ) : (
        <button type="button" onClick={() => refetch()} disabled={isFetching} className={action('secondary')}>{isFetching ? 'Writing…' : 'Show it'}</button>
      )}
    </Block>
  )
}
