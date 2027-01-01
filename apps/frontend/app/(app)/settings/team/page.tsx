'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'

import { Block, PageHead, ROWS } from '@/components/settings/parts'
import { action } from '@/components/shared/action'
import { CopyField } from '@/components/shared/copy-field'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import { FIELD } from '@/components/shared/field'
import { LoadError } from '@/components/shared/load-error'
import { NeedsAccount } from '@/components/shared/needs-account'
import { useCurrentUser } from '@/hooks/use-current-user'
import { problemText } from '@/hooks/use-datasets'
import { useWorkspace } from '@/hooks/use-workspace'
import { api, setWorkspaceId, type Role, type Team } from '@/lib/api'
import { shortDate } from '@/lib/utils'

const ROLES: Record<Role, { label: string; can: string }> = {
  viewer: { label: 'Viewer', can: 'Reads everything, asks questions, starts investigations and checks reports. Changes nothing.' },
  editor: { label: 'Editor', can: 'Everything a viewer can, and adds data, changes definitions, sets goals, builds dashboards and shares.' },
  admin: { label: 'Admin', can: 'Everything an editor can, and invites or removes people, sets up delivery and reads the activity log.' },
  owner: { label: 'Owner', can: 'Everything. There is one, and their role cannot be changed.' },
}
const failed = (e: unknown) => toast.error(problemText(e, 'That did not work. Try again.'))
type Member = Team['members'][number]

export default function TeamPage() {
  const { data, isLoading, isError, refetch } = useQuery({ queryKey: ['team'], queryFn: api.team.get })
  const { canManage } = useWorkspace()
  const { isGuest } = useCurrentUser()
  return (
    <div className="space-y-14">
      <PageHead title="Team">Everyone here works from the same data, the same definitions and the same receipts.</PageHead>
      {isLoading && <div className="h-64 animate-pulse bg-ink/10 motion-reduce:animate-none" aria-busy="true" aria-label="Loading the team" />}
      {isError && !data && <LoadError what="the team" onRetry={() => refetch()} />}
      {data && (
        <>
          <People team={data} />
          {canManage && (isGuest ? (
            <Block title="Invite someone"><NeedsAccount to="invite people" /></Block>
          ) : (
            <Invites team={data} />
          ))}
          <Block title="What each role can do">
            <dl className={ROWS}>
              {(['viewer', 'editor', 'admin', 'owner'] as const).map((r) => (
                <div key={r} className="grid gap-x-6 border-b border-ink/20 py-3 sm:grid-cols-[7rem_1fr]">
                  <dt className="font-medium">{ROLES[r].label}</dt>
                  <dd className="leading-relaxed text-ink-mute">{ROLES[r].can}</dd>
                </div>
              ))}
            </dl>
          </Block>
          {canManage && <Name key={data.workspace.name} name={data.workspace.name} />}
        </>
      )}
    </div>
  )
}

function People({ team }: { team: Team }) {
  const qc = useQueryClient()
  const { isGuest } = useCurrentUser()
  // Who goes is kept after the dialog closes, or it would say "Remove undefined?" while it fades.
  const [leaving, setLeaving] = useState<Member | null>(null)
  const [asking, setAsking] = useState(false)
  const refresh = () => qc.invalidateQueries({ queryKey: ['team'] })
  const setRole = useMutation({
    mutationFn: ({ person, role }: { person: Member; role: Role }) => api.team.setRole(person.id, role),
    onSuccess: (_, { person, role }) => toast.success(`${person.name} is now ${role === 'viewer' ? 'a' : 'an'} ${role}`),
    onError: failed,
    onSettled: refresh,
  })
  const remove = useMutation({
    mutationFn: (m: Member) => api.team.remove(m.id),
    onSuccess: (_, m) => {
      if (m.you) {
        setWorkspaceId(null)
        window.location.assign('/dashboard')
        return
      }
      setAsking(false)
      refresh()
      toast.success(`${m.name} no longer has access`)
    },
    onError: failed,
  })
  const grantable: Role[] = team.role === 'owner' ? ['viewer', 'editor', 'admin'] : ['viewer', 'editor']
  return (
    <Block title={team.workspace.name} note={`${team.members.length} ${team.members.length === 1 ? 'person' : 'people'}`}>
      <ul className={ROWS}>
        {team.members.map((m) => (
          <li key={m.id} className="flex flex-wrap items-center gap-x-6 gap-y-3 border-b border-ink/20 py-4">
            <div className="min-w-0 flex-1 basis-56">
              <p className="truncate font-medium">{m.name}{m.you && <span className="font-normal text-ink-mute"> (you)</span>}</p>
              {/* The address of a demo is made up. */}
              {!isGuest && <p className="truncate text-sm text-ink-mute">{m.email}</p>}
            </div>
            {m.manageable && !m.you ? (
              <select
                aria-label={`Role of ${m.name}`}
                value={setRole.isPending && setRole.variables.person.id === m.id ? setRole.variables.role : m.role}
                disabled={setRole.isPending}
                onChange={(e) => setRole.mutate({ person: m, role: e.target.value as Role })}
                className="min-h-10 border border-ink/40 bg-paper-card px-3 py-1.5 text-base focus:outline focus:outline-2 focus:outline-offset-2 focus:outline-ink sm:text-sm"
              >
                {grantable.map((r) => <option key={r} value={r}>{ROLES[r].label}</option>)}
              </select>
            ) : (
              <span className="text-sm">{ROLES[m.role].label}</span>
            )}
            {(m.you ? m.role !== 'owner' : m.manageable) && (
              <button
                type="button"
                onClick={() => {
                  setLeaving(m)
                  setAsking(true)
                }}
                aria-label={m.you ? `Leave ${team.workspace.name}` : `Remove ${m.name}`}
                className={action('quiet')}
              >
                {m.you ? 'Leave' : 'Remove'}
              </button>
            )}
          </li>
        ))}
      </ul>
      <DeleteDialog
        open={asking}
        onClose={() => setAsking(false)}
        pending={remove.isPending}
        confirm={leaving?.you ? 'Leave' : 'Remove'}
        title={leaving?.you ? `Leave ${team.workspace.name}?` : `Remove ${leaving?.name}?`}
        description={
          leaving?.you
            ? 'You lose access straight away. An admin can invite you back.'
            : 'They lose access straight away, and their API keys for this workspace stop working. What they made stays.'
        }
        onConfirm={() => leaving && remove.mutate(leaving)}
      />
    </Block>
  )
}

function Invites({ team }: { team: Team }) {
  const qc = useQueryClient()
  const [role, setRole] = useState<Role>('viewer')
  const [made, setMade] = useState<{ id: string; email: string; url: string } | null>(null)
  const refresh = () => qc.invalidateQueries({ queryKey: ['team'] })
  const invite = useMutation({
    mutationFn: api.team.invite,
    onSuccess: (r) => {
      setMade({ id: r.id, email: r.email, url: r.url })
      refresh()
    },
    onError: failed,
  })
  const cancel = useMutation({
    mutationFn: api.team.cancelInvite,
    onSuccess: (_, id) => {
      setMade((m) => (m?.id === id ? null : m))
      refresh()
      toast.success('Invite cancelled. Its link no longer works.')
    },
    onError: failed,
  })
  return (
    <Block title="Invite someone" note="You get a link to send them yourself. It works once, and only for that email address.">
      <form
        className="grid gap-4 sm:grid-cols-[1fr_10rem_auto] sm:items-end"
        onSubmit={(e) => {
          e.preventDefault()
          const form = e.currentTarget
          invite.mutate(
            { email: String(new FormData(form).get('email')).trim(), role },
            { onSuccess: () => form.reset() },
          )
        }}
      >
        <label className="block text-sm font-medium">
          Email
          <input name="email" type="email" required autoComplete="off" className={FIELD} />
        </label>
        <label className="block text-sm font-medium">
          Role
          <select value={role} onChange={(e) => setRole(e.target.value as Role)} aria-describedby="role-can" className={FIELD}>
            <option value="viewer">Viewer</option>
            <option value="editor">Editor</option>
            {team.role === 'owner' && <option value="admin">Admin</option>}
          </select>
        </label>
        <button type="submit" disabled={invite.isPending} className={action('primary')}>
          {invite.isPending ? 'Making…' : 'Make invite link'}
        </button>
        <p id="role-can" className="text-sm leading-relaxed text-ink-mute sm:col-span-3">{ROLES[role].can}</p>
      </form>
      <div role="status">
        {made && (
          <div className="mt-6 border border-ink bg-paper-card p-5 shadow-[4px_4px_0_#0A0A0A]">
            <p className="mb-3 break-words font-medium">Send this link to {made.email}. It is shown only once.</p>
            <CopyField value={made.url} label={`Invite link for ${made.email}`} />
          </div>
        )}
      </div>
      {team.invites.length > 0 && (
        <>
          <h3 className="mt-8 font-medium">Waiting for an answer</h3>
          <p className="mt-1 text-sm text-ink-mute">Lost the link? Make a new one. The old one then stops working.</p>
          <ul className="mt-3 border-t border-ink/20">
            {team.invites.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-x-6 gap-y-1 border-b border-ink/20 py-3">
                <div className="min-w-0 flex-1 basis-56">
                  <p className="truncate">{i.email}</p>
                  <p className="text-sm text-ink-mute">{ROLES[i.role].label}, open until {shortDate(i.expires_at)}</p>
                </div>
                <button
                  type="button"
                  onClick={() => invite.mutate({ email: i.email, role: i.role })}
                  disabled={invite.isPending || cancel.isPending}
                  aria-label={`Make a new link for ${i.email}`}
                  className={action('quiet')}
                >
                  Make a new link
                </button>
                <button
                  type="button"
                  onClick={() => cancel.mutate(i.id)}
                  disabled={invite.isPending || cancel.isPending}
                  aria-label={`Cancel the invite for ${i.email}`}
                  className={action('quiet')}
                >
                  Cancel invite
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </Block>
  )
}

function Name({ name }: { name: string }) {
  const qc = useQueryClient()
  const [text, setText] = useState(name)
  const save = useMutation({
    mutationFn: api.workspaces.rename,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['team'] })
      qc.invalidateQueries({ queryKey: ['workspaces'] })
      toast.success('Name saved')
    },
    onError: failed,
  })
  return (
    <Block title="Workspace name" note="Shown to the people you invite, and at the top of every delivery.">
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate(text.trim())
        }}
      >
        <label className="w-full max-w-sm text-sm font-medium">
          Name
          <input value={text} onChange={(e) => setText(e.target.value)} maxLength={80} required className={FIELD} />
        </label>
        <button type="submit" disabled={save.isPending || !text.trim() || text.trim() === name} className={action('secondary')}>
          {save.isPending ? 'Saving…' : 'Save name'}
        </button>
      </form>
    </Block>
  )
}
