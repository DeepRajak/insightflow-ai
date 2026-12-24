'use client'

import { useInfiniteQuery, useMutation, useQuery } from '@tanstack/react-query'
import Link from 'next/link'
import { useState } from 'react'
import { toast } from 'sonner'

import { AdminsOnly, PageHead } from '@/components/settings/parts'
import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import { LoadError } from '@/components/shared/load-error'
import { useDashboards } from '@/hooks/use-dashboards'
import { problemText, useDatasets } from '@/hooks/use-datasets'
import { useDocuments } from '@/hooks/use-documents'
import { useInvestigations } from '@/hooks/use-investigations'
import { useWorkspace } from '@/hooks/use-workspace'
import { api, type ActivityEvent } from '@/lib/api'
import { cn, parseTime } from '@/lib/utils'

const AREAS = [
  ['', 'Everything'], ['auth', 'Signing in'], ['dataset', 'Data'], ['metric', 'Definitions'], ['query', 'Questions and SQL'],
  ['investigation', 'Investigations'], ['document', 'Checked reports'], ['goal', 'Goals'], ['dashboard', 'Dashboards'],
  ['report', 'PDFs'], ['team', 'Team'], ['workspace', 'Workspace'], ['delivery', 'Delivery'], ['key', 'API keys'],
  ['mcp', 'Claude and MCP'], ['audit', 'Log exports'],
] as const

export default function ActivityPage() {
  const { canManage, current } = useWorkspace()
  return (
    <div className="space-y-10">
      <PageHead title="Activity">Who did what, and when. It covers people, scheduled jobs and other assistants, and nobody can edit it here.</PageHead>
      {canManage ? <Log /> : current ? <AdminsOnly what="The activity log" /> : <Loading />}
    </div>
  )
}

const Loading = () => (
  <div className="h-64 animate-pulse bg-ink/10 motion-reduce:animate-none" aria-busy="true" aria-label="Loading the activity log" />
)

function Log() {
  const [area, setArea] = useState('')
  const { data, isError, refetch, fetchNextPage, hasNextPage, isFetchingNextPage, isFetchNextPageError } = useInfiniteQuery({
    queryKey: ['activity', area],
    queryFn: ({ pageParam }) => api.activity.list({ before: pageParam, area }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => (last.more ? last.events.at(-1)?.at : undefined),
    staleTime: 0,
  })
  const save = useMutation({
    mutationFn: api.activity.export,
    onSuccess: (file) => {
      const url = URL.createObjectURL(file)
      Object.assign(document.createElement('a'), { href: url, download: 'insightflow-activity.csv' }).click()
      URL.revokeObjectURL(url)
    },
    onError: (e) => toast.error(problemText(e, 'Could not export the log.')),
  })
  const events = data?.pages.flatMap((p) => p.events) ?? []
  const pageOf = usePages()
  const who = useNames()
  const days: Array<{ name: string; events: ActivityEvent[] }> = []
  for (const e of events) {
    const name = parseTime(e.at).toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })
    if (days.at(-1)?.name === name) days.at(-1)?.events.push(e)
    else days.push({ name, events: [e] })
  }
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <label className="w-full text-sm font-medium sm:w-64">
          Show
          <select value={area} onChange={(e) => setArea(e.target.value)} className={FIELD}>
            {AREAS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <button type="button" onClick={() => save.mutate()} disabled={save.isPending} className={action('small')}>
          {save.isPending ? 'Exporting…' : 'Export all as CSV'}
        </button>
      </div>
      {!data && (isError ? <LoadError what="the activity log" onRetry={() => refetch()} /> : <Loading />)}
      {data && !events.length && (
        <p className="text-lg text-ink-mute">
          {area ? 'Nothing of this kind has happened in this workspace yet.' : 'Nothing has happened in this workspace yet.'}
        </p>
      )}
      <div className="space-y-10">
        {days.map((d) => (
          <section key={d.name}>
            <h2 className="heading-display border-b border-ink pb-2 text-2xl">{d.name}</h2>
            <ol>{d.events.map((e) => <Entry key={e.id} event={e} who={who(e.actor)} pageOf={pageOf} />)}</ol>
          </section>
        ))}
      </div>
      {isFetchNextPageError && <p role="alert">The earlier ones did not load. Try again in a moment.</p>}
      {hasNextPage && (
        <button type="button" onClick={() => fetchNextPage()} disabled={isFetchingNextPage} className={action('secondary')}>
          {isFetchingNextPage ? 'Loading…' : 'Show earlier'}
        </button>
      )}
    </>
  )
}

/** People by name. Someone who has left keeps their address, and a team of one needs neither. */
function useNames() {
  const { data } = useQuery({ queryKey: ['team'], queryFn: api.team.get })
  const names = new Map(data?.members.map((m) => [m.email, m.name]))
  const alone = names.size === 1
  return (email: string) => (alone && names.has(email) ? '' : names.get(email) || email)
}

type Thing = 'dataset' | 'dashboard' | 'investigation' | 'document'
type PageOf = (kind: string, name: string | null | undefined, id?: string | null) => string | undefined

/** Older entries keep only a name. It leads somewhere when exactly one thing is still called that. */
function usePages(): PageOf {
  const { data: datasets } = useDatasets()
  const { data: dashboards } = useDashboards()
  const { data: investigations } = useInvestigations()
  const { data: documents } = useDocuments()
  const all: Record<Thing, Array<{ id: string; name: string }>> = {
    dataset: datasets ?? [],
    dashboard: dashboards ?? [],
    investigation: investigations?.map((i) => ({ id: i.id, name: i.title })) ?? [],
    document: documents?.map((d) => ({ id: d.id, name: d.title })) ?? [],
  }
  return (kind, name, id) => {
    if (id) {
      const thing = (Object.keys(all) as Thing[]).find((t) => all[t].some((x) => x.id === id))
      return thing && `/${thing}s/${id}`
    }
    const found = name && kind in all ? all[kind as Thing].filter((x) => x.name === name) : []
    return found.length === 1 ? `/${kind}s/${found[0].id}` : undefined
  }
}

/** Where the whole kind is listed, for things that have no page of their own. */
const LISTS: Record<string, string> = {
  goal: '/goals', team: '/settings/team', workspace: '/settings/team', delivery: '/settings/delivery', key: '/settings/assistants',
}

const VIA = { web: '', mcp: 'through another assistant', schedule: 'on a schedule' } as const

/** What the server calls each detail, in words. Anything new falls back to its own name. */
const NAMES: Record<string, string> = {
  how: 'With', source: 'From', table: 'Table', file: 'File', hidden: 'Hidden from the AI', shown: 'Shown to the AI',
  links_closed: 'Public links closed', kind: 'By', cadence: 'How often', only_news: 'Only when something is new',
  active: 'Switched on', dataset: 'Dataset', goal: 'Goal', each: 'Every', days: 'Days the link works', sql: 'Queries included',
  asked: 'Asked', expression: 'Worked out as', role: 'Role', rows: 'Rows', prefix: 'Key starts with', was: 'Before', now: 'After',
}

function words(value: unknown): string {
  if (typeof value === 'boolean') return value ? 'yes' : 'no'
  if (typeof value === 'number') return value.toLocaleString('en-US')
  if (Array.isArray(value)) return value.map(words).join(', ')
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}

const LINK = 'link hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink'

function Entry({ event: e, who, pageOf }: { event: ActivityEvent; who: string; pageOf: PageOf }) {
  const details = Object.entries(e.detail ?? {}).filter(([, v]) => v != null && v !== '')
  const time = parseTime(e.at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
  const [kind, did] = e.action.split('.')
  const gone = /deleted|removed|revoked|cancelled/.test(did ?? '')
  const page = gone ? undefined : LISTS[kind] ?? pageOf(kind, e.target, e.target_id)
  const by = [who, VIA[e.via]].filter(Boolean).join(', ')
  return (
    <li className="grid grid-cols-[3.5rem_minmax(0,1fr)] gap-y-1 border-b border-ink/15 py-3 sm:grid-cols-[4rem_minmax(0,1fr)_minmax(0,16rem)] sm:gap-x-6">
      <time dateTime={e.at} className="tabular text-sm leading-6 text-ink-mute">{time}</time>
      <p className={cn('break-words text-sm leading-6 text-ink-mute sm:order-3 sm:text-right', !who && 'first-letter:uppercase')}>{by}</p>
      <div className="col-span-2 min-w-0 sm:col-span-1">
        <p className="break-words">
          {e.label}
          {e.target && e.action !== 'query.sql' && (
            <>, {page ? <Link href={page} className={cn(LINK, 'font-medium')}>{e.target}</Link> : <span className="font-medium">{e.target}</span>}</>
          )}
        </p>
        {e.target && e.action === 'query.sql' && (
          <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap break-words font-mono text-xs leading-relaxed" tabIndex={0} aria-label="The SQL">{e.target}</pre>
        )}
        {details.length > 0 && (
          <p className="mt-0.5 flex flex-wrap gap-x-4 text-sm text-ink-mute">
            {details.map(([k, v]) => {
              const dataset = k === 'dataset' && typeof v === 'string' ? pageOf('dataset', v) : undefined
              return (
                <span key={k} className="min-w-0 break-words">
                  {NAMES[k] ?? k.replaceAll('_', ' ')}: {dataset ? <Link href={dataset} className={LINK}>{words(v)}</Link> : words(v)}
                </span>
              )
            })}
          </p>
        )}
      </div>
    </li>
  )
}
