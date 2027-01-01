'use client'

import Link from 'next/link'

import { NeedsData } from '@/components/brief/needs-data'
import { SeeQuery } from '@/components/brief/see-query'
import { SeriesFigure, hasFigure, redIs } from '@/components/brief/series-figure'
import { StillWorking } from '@/components/brief/still-working'
import { Sparkline } from '@/components/charts/sparkline'
import { FallsShort } from '@/components/goals/falls-short'
import { GoalMeter, MeterKey } from '@/components/goals/meter'
import { GoalStamp, byUrgency, goalAmount, goalHref, goalName, inTrouble } from '@/components/goals/status'
import { StartInvestigationDialog } from '@/components/investigation/start-dialog'
import { VerdictStamp } from '@/components/investigation/verdict'
import { action } from '@/components/shared/action'
import { WakingNotice } from '@/components/shared/waking'
import { useAddSample } from '@/hooks/use-datasets'
import { useCurrentUser } from '@/hooks/use-current-user'
import { useBriefSeen, useDismissInsight, useSnoozeInsight } from '@/hooks/use-insights'
import { useBrief, useStartInvestigation } from '@/hooks/use-investigations'
import { useWorkspace } from '@/hooks/use-workspace'
import type { Brief, BriefStory, Goal } from '@/lib/api'
import { cn, formatChange, formatMeasure, parseTime, relativeTime } from '@/lib/utils'

/** A dot after one of these does not end the sentence: "Revenue in St. Louis fell". */
const SHORT = /^(?:St|Mt|Ft|Dr|Mrs?|Ms|Jr|Sr|Co|Inc|Ltd|Corp|No|vs|[A-Z]|(?:[A-Z]\.)+[A-Z])$/

/** "Revenue fell 12.6%. West accounts for it." becomes a headline and the rest. */
function splitHeadline(text: string): [string, string] {
  for (const m of text.matchAll(/(\S+)\.\s+(?=\S)/g)) {
    if (SHORT.test(m[1])) continue
    const at = m.index ?? 0
    return [text.slice(0, at + m[1].length), text.slice(at + m[0].length).trim()]
  }
  return [text.replace(/\.$/, ''), '']
}

/** The server compares with what is usual once a measure has this many periods. */
const ENOUGH = 8

const today = () => new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })

/** "21 December", with the year when it is not this one. */
function foundOn({ created_at }: BriefStory): string {
  const date = parseTime(created_at)
  const year = date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric'
  return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year })
}

/** Why it matters, or that it does not. From how the finding was made, not from a model. */
function weight(story: BriefStory): string {
  switch (story.kind) {
    case 'anomaly':
      return story.severity === 'critical'
        ? 'This is a large move, well outside the usual range. Look at it first.'
        : 'This is outside the usual range, so it is worth a look.'
    case 'segment':
      return 'The total looks ordinary, so this is easy to miss.'
    case 'trend':
      return 'No single step was unusual. They add up because they all went the same way.'
    case 'recovery':
      return 'Nothing to do here. It is back inside the usual range.'
    case 'stale':
      return 'Until it updates, everything here about this dataset is out of date.'
    case 'data_change':
      return 'Check this before you trust the other figures from this dataset.'
    default:
      return ''
  }
}

export default function BriefPage() {
  const { data, isLoading, isError, isFetching, refetch } = useBrief()
  const { canManage } = useWorkspace()
  const { isGuest } = useCurrentUser()
  useBriefSeen(data)

  if (isLoading) return <BriefSkeleton />
  if (isError && !data) {
    return (
      <div role="alert" className="max-w-lg py-10">
        <h1 className="heading-display text-4xl">The Brief did not load</h1>
        <p className="mt-3 text-ink-mute">The server did not answer. It may still be waking up.</p>
        <button type="button" onClick={() => refetch()} disabled={isFetching} className={action('secondary', 'mt-6')}>
          {isFetching ? 'Trying…' : 'Try again'}
        </button>
      </div>
    )
  }
  if (!data) return <BriefSkeleton />
  if (!data.dataset_count) return <FirstRun />

  const troubled = Boolean(data.sources?.length || data.attention.length)
  return (
    <div className="space-y-12 md:space-y-16">
      <div>
        {/* By id, or the buttons of the next story stay off after the first is put away. */}
        {data.lead ? <Lead key={data.lead.id} lead={data.lead} /> : <Quiet brief={data} checking={isFetching} onCheck={() => refetch()} />}
        {canManage && !isGuest && data.delivered === false && (
          <Link href="/settings/delivery" className={action('quiet', 'mt-3')}>Get this by email or Slack</Link>
        )}
      </div>
      {troubled && <Attention sources={data.sources ?? []} items={data.attention} />}
      {data.stories.length > 0 && <Stories stories={data.stories} more={data.more_findings ?? 0} />}
      {data.goals.length > 0 && <Goals goals={data.goals} />}
      <Pulse brief={data} />
      <Recent brief={data} />
    </div>
  )
}

function Lead({ lead }: { lead: BriefStory }) {
  const [headline, rest] = splitHeadline(lead.text)
  const series = lead.data.series ?? []
  const drawn = hasFigure(series)
  const matters = weight(lead)
  return (
    <header className="border-b border-ink pb-8">
      <div className="grid items-end gap-x-10 gap-y-8 lg:grid-cols-12">
        <div className={drawn ? 'lg:col-span-7' : 'lg:col-span-10'}>
          <p className="text-sm text-ink-mute">
            Found {foundOn(lead)}, from <Link href={`/datasets/${lead.dataset_id}`} className="link hover:text-ink">{lead.dataset_name}</Link>
          </p>
          <h1 className="heading-display mt-3 break-words text-[2.4rem] sm:text-6xl xl:text-7xl">{headline}</h1>
          {rest && <p className="mt-5 max-w-xl text-lg leading-relaxed">{rest}</p>}
          {matters && <p className={cn('max-w-xl leading-relaxed text-ink-mute', rest ? 'mt-2' : 'mt-5 text-lg')}>{matters}</p>}
          <StoryActions story={lead} main />
        </div>
        {drawn && (
          <SeriesFigure
            points={series}
            className="lg:col-span-5"
            caption={`${lead.data.metric_label ?? 'This measure'}, the last ${Math.min(series.length, 10)} ${lead.data.grain ?? 'period'}s. ${redIs(lead.data.grain)}`}
          />
        )}
      </div>
      {/* Below both columns, so opening it moves neither. */}
      <SeeQuery sql={lead.sql} of="this finding" className="mt-4" />
    </header>
  )
}

/** Nothing stands out, or the first data is still being read. */
function Quiet({ brief, checking, onCheck }: { brief: Brief; checking: boolean; onCheck: () => void }) {
  const reading = brief.processing.map((p) => p.dataset_name)
  const first = brief.pulse[0]
  const metric = first?.metrics[0]
  const drawn = hasFigure(metric?.series)
  const measures = brief.pulse.flatMap((p) => p.metrics)
  // With no figures, or only a few periods of them, "nothing unusual" would claim a check that never ran.
  const watched = measures.some((m) => m.series.filter((p) => p.value != null).length >= ENOUGH)
  // Writing down what a change was closes its finding, so say that and not that nothing moved.
  const settled = brief.investigations.find((i) => i.outcome)?.outcome
  const [title, text] = reading.length
    ? ['Reading your data', `${reading.join(' and ')} will be ready in under a minute. This page updates by itself.`]
    : watched
      ? ['Nothing new to look at', settled ? `The last change you looked into has an answer: ${settled}` : 'Apart from anything you dismissed or snoozed, every measure we follow is inside its usual range. You can still look into any of them.']
      : measures.length
        ? ['Too early to say what is usual', `It takes at least ${ENOUGH} periods of data to tell an unusual change from an ordinary one. You can still compare two periods yourself.`]
        : ['Nothing to compare yet', 'None of your datasets has dates that go back far enough to say what is usual. You can still ask questions of them.']
  return (
    <header className="grid items-center gap-x-10 gap-y-8 border-b border-ink pb-10 lg:grid-cols-12">
      <div className="lg:col-span-7">
        <p className="text-sm text-ink-mute">{today()}</p>
        <h1 className="heading-display mt-3 text-5xl sm:text-6xl">{title}</h1>
        <p className="mt-5 max-w-md text-lg leading-relaxed text-ink-mute">{text}</p>
        {reading.length > 0 ? (
          <StillWorking key={reading.join()} checking={checking} onCheck={onCheck} />
        ) : measures.length > 0 ? (
          <StartInvestigationDialog>
            <button type="button" className={action('primary', 'mt-7')}>Investigate a change</button>
          </StartInvestigationDialog>
        ) : (
          <Link href="/datasets" className={action('primary', 'mt-7')}>Open your datasets</Link>
        )}
      </div>
      {metric && drawn && (
        <SeriesFigure
          points={metric.series}
          className="lg:col-span-5"
          caption={`${metric.label} in ${first.dataset_name}, the last ${Math.min(metric.series.length, 10)} ${first.grain ?? 'period'}s. ${redIs(first.grain)}`}
        />
      )}
    </header>
  )
}

function StoryActions({ story, main = false }: { story: BriefStory; main?: boolean }) {
  const start = useStartInvestigation()
  const snooze = useSnoozeInsight()
  const dismiss = useDismissInsight()
  const { canEdit } = useWorkspace()
  const starting = start.isPending || start.isSuccess
  const leaving = snooze.isPending || snooze.isSuccess || dismiss.isPending || dismiss.isSuccess
  const look = action(main ? 'primary' : 'small')
  return (
    <div className={cn('flex flex-wrap items-center gap-x-6 gap-y-2', main ? 'mt-7' : 'mt-3')}>
      {story.investigation_id ? (
        <Link href={`/investigations/${story.investigation_id}`} className={look}>
          {story.investigation_title ? 'Read the investigation' : 'Follow the investigation'}
        </Link>
      ) : story.data.metric ? (
        <button
          type="button"
          onClick={() => start.mutate({ dataset_id: story.dataset_id, insight_id: story.id })}
          disabled={starting || leaving}
          className={look}
        >
          {starting ? 'Starting…' : 'See where it came from'}
        </button>
      ) : (
        <Link
          href={story.kind === 'goal' ? goalHref((story.data as { goal_id?: string }).goal_id) : `/datasets/${story.dataset_id}${story.kind === 'data_change' ? '#changes' : ''}`}
          className={look}
        >
          {story.kind === 'goal' ? 'See the goal' : story.kind === 'data_change' ? 'See what changed' : 'Open the dataset'}
        </Link>
      )}
      {canEdit && (
        <>
          <button type="button" onClick={() => snooze.mutate({ id: story.id, days: 7 })} disabled={leaving} className={action('quiet')}>
            Snooze for a week
          </button>
          <button type="button" onClick={() => dismiss.mutate({ id: story.id })} disabled={leaving} className={action('quiet')}>
            Dismiss
          </button>
        </>
      )}
    </div>
  )
}

function Section({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <section>
      <div className="mb-6 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h2 className="heading-display min-w-0 break-words text-3xl">{title}</h2>
        {note && <p className="text-sm text-ink-mute">{note}</p>}
      </div>
      {children}
    </section>
  )
}

/** Sources that stopped come first: the figures on this page still look current. */
function Attention({ sources, items }: { sources: NonNullable<Brief['sources']>; items: Brief['attention'] }) {
  const row = 'grid gap-1 border-b border-ink/20 py-4 md:grid-cols-[16rem_1fr] md:gap-8'
  return (
    <Section title="Needs your attention">
      <ul className="border-t border-ink/20">
        {sources.map((s) => (
          <li key={s.id} className={row}>
            <Link href={`/datasets/${s.id}`} className="link w-fit break-words font-medium">{s.name}</Link>
            <div className="max-w-3xl">
              <p>The last update failed, so its figures here are from the one before.</p>
              <p className="mt-1 break-words text-ink-mute">{s.error}</p>
            </div>
          </li>
        ))}
        {items.map((a) => (
          <li key={`${a.dataset_id}-${a.text}`} className={row}>
            <Link href={`/datasets/${a.dataset_id}`} className="link w-fit break-words font-medium">{a.dataset_name}</Link>
            <p className="max-w-3xl text-ink-mute">
              {a.text}
              {a.more ? ` ${a.more} more note${a.more === 1 ? '' : 's'} on the dataset page.` : ''}
            </p>
          </li>
        ))}
      </ul>
    </Section>
  )
}

function Stories({ stories, more }: { stories: BriefStory[]; more: number }) {
  return (
    <Section
      title="Also changed"
      note={more ? `${more} older ${more === 1 ? 'finding moves' : 'findings move'} up as you dismiss these` : undefined}
    >
      <div className="grid gap-x-10 gap-y-8 md:grid-cols-2">
        {stories.map((s) => {
          const [headline, rest] = splitHeadline(s.text)
          const matters = weight(s)
          return (
            <article key={s.id} className="border-t border-ink pt-4">
              <p className="text-sm text-ink-mute">Found {foundOn(s)}, from {s.dataset_name}</p>
              <h3 className="heading-display mt-1 break-words text-2xl">{headline}</h3>
              {(rest || matters) && <p className="mt-2 text-ink-mute">{[rest, matters].filter(Boolean).join(' ')}</p>}
              <StoryActions story={s} />
              <SeeQuery sql={s.sql} of={headline} className="mt-1" />
            </article>
          )
        })}
      </div>
    </Section>
  )
}

function Goals({ goals }: { goals: Goal[] }) {
  const shown = byUrgency(goals).slice(0, 4)
  return (
    <Section title="Goals">
      <ul className="border-t border-ink/20">
        {shown.map((g) => (
          // The whole row leads to the goal. What else can be pressed lies on top of that.
          <li key={g.id} className="group relative grid items-center gap-x-8 gap-y-2 border-b border-ink/20 py-4 md:grid-cols-[minmax(0,1.1fr)_minmax(0,1.4fr)_9rem]">
            <div className="min-w-0 break-words">
              <Link
                href={goalHref(g.id)}
                className="font-medium underline-offset-4 after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:outline focus-visible:after:outline-2 focus-visible:after:outline-ink group-hover:underline"
              >
                {goalName(g)}
              </Link>
              <p className="text-sm text-ink-mute">{g.dataset_name}</p>
            </div>
            {g.progress?.so_far != null ? (
              <div>
                <GoalMeter goal={g} />
                <div className="mt-1 flex flex-wrap items-center justify-between gap-x-6">
                  <p className="tabular text-sm">
                    {goalAmount(g, g.progress.so_far)} <span className="text-ink-mute">of {goalAmount(g, g.target)}</span>
                  </p>
                  {inTrouble(g) && <FallsShort goal={g} look="quiet" className="relative z-10 -mb-2" />}
                </div>
              </div>
            ) : (
              <p className="text-sm text-ink-mute">{g.progress?.note}</p>
            )}
            <span className="md:justify-self-end"><GoalStamp goal={g} /></span>
          </li>
        ))}
      </ul>
      {shown.some((g) => g.progress?.so_far != null) && <MeterKey goals={shown} className="mt-4" />}
      <Link href="/goals" className={action('quiet', 'mt-4')}>
        {goals.length > shown.length ? `See all ${goals.length} goals` : 'See the forecasts'}
      </Link>
    </Section>
  )
}

/** So that a row of tiles never ends in a hole. */
const COLUMNS: Record<number, string> = {
  1: 'grid-cols-1',
  2: 'grid-cols-2',
  3: 'grid-cols-2 max-sm:[&>:first-child]:col-span-full sm:grid-cols-3',
  4: 'grid-cols-2 xl:grid-cols-4',
}

function Pulse({ brief }: { brief: Brief }) {
  const shown = brief.pulse.filter((p) => p.metrics.length > 0)
  return <>{shown.map((p) => (
    <Section
      key={p.dataset_id}
      title={p.dataset_name}
      note={[
        p.period && `${p.period.label[0].toUpperCase()}${p.period.label.slice(1)}, against ${p.previous_period?.phrase}`,
        p.loaded_at && `Loaded ${relativeTime(p.loaded_at)}`,
      ].filter(Boolean).join('. ')}
    >
      <ul className={cn('grid gap-3 sm:gap-4', COLUMNS[p.metrics.length] ?? COLUMNS[4])}>
        {p.metrics.map((m) => {
          const value = formatMeasure(m.current, m.format, m.currency)
          return (
            // On a phone an open query needs the whole row. Closed, every tile of a row is as high as the others.
            <li key={m.key} className="flex min-w-0 flex-col border border-ink/25 bg-paper-card p-4 max-sm:has-[details[open]]:col-span-full sm:p-5">
              <h3 className="text-sm text-ink-mute">{m.label}</h3>
              <p className={cn('mt-2 break-words font-semibold sm:text-3xl', value.length > 8 ? 'text-xl' : 'text-2xl')}>{value}</p>
              <div className="mt-3 flex flex-wrap items-end justify-between gap-3">
                <p className="tabular text-sm">
                  {formatChange(m.change_pct, m.previous)}
                  {Boolean(m.previous) && (
                    <span className="block text-ink-mute">from {formatMeasure(m.previous, m.format, m.currency)}</span>
                  )}
                </p>
                <Sparkline points={m.series} emphasis={brief.lead?.dataset_id === p.dataset_id && brief.lead.data.metric === m.key} />
              </div>
              <SeeQuery sql={m.sql} of={m.label} className="-mb-2.5 mt-auto pt-1.5" />
            </li>
          )
        })}
      </ul>
      <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-2">
        <Link href={`/ask?dataset=${p.dataset_id}`} className={action('small')}>Ask a question</Link>
        <StartInvestigationDialog datasetId={p.dataset_id}>
          <button type="button" className={action('quiet')}>Investigate another measure</button>
        </StartInvestigationDialog>
      </div>
    </Section>
  ))}</>
}

function Recent({ brief }: { brief: Brief }) {
  if (!brief.investigations.length) return null
  return (
    <Section title="Recent investigations">
      <ul className="border-t border-ink/20">
        {brief.investigations.map((i) => (
          <li key={i.id} className="border-b border-ink/20">
            <Link href={`/investigations/${i.id}`} className="group flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2 py-4">
              <span className="heading-display min-w-0 max-w-3xl break-words text-xl underline-offset-4 group-hover:underline">{i.title}</span>
              <span className="flex items-center gap-4 text-sm text-ink-mute">
                {i.verdict ? <VerdictStamp verdict={i.verdict} /> : i.status === 'failed' ? 'Did not finish' : 'Working'}
                {relativeTime(i.created_at)}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      <Link href="/investigations" className={action('quiet', 'mt-4')}>See all investigations</Link>
    </Section>
  )
}

// A shape to show before there is any data. It is labelled as a drawing.
const DRAWING = [69, 77, 74, 80, 78, 85, 83, 88, 86, 60].map((value, i) => ({ period: String(i), value }))

function FirstRun() {
  const sample = useAddSample()
  const { canEdit, current } = useWorkspace()
  if (current && !canEdit) {
    return (
      <div className="max-w-xl py-10">
        <h1 className="heading-display break-words text-5xl">{current.name} has no data yet</h1>
        <NeedsData className="mt-5 text-lg" />
      </div>
    )
  }
  const adding = sample.isPending || sample.isSuccess
  return (
    <div className="space-y-12 md:space-y-16">
      <div className="grid items-center gap-10 py-2 lg:grid-cols-12 lg:py-6">
        <div className="lg:col-span-7">
          <h1 className="heading-display text-5xl sm:text-6xl">See what changed, and where</h1>
          <p className="mt-5 max-w-lg text-lg leading-relaxed text-ink-mute">
            Start with a made-up outdoor shop where something went wrong last week. It takes a few seconds, and you can
            delete it whenever you like.
          </p>
          <div className="mt-7 flex flex-wrap items-center gap-3">
            <button type="button" onClick={() => sample.mutate()} disabled={adding} className={action()}>
              {adding ? 'Adding…' : 'Try a sample shop'}
            </button>
            <Link href="/datasets?add=1" className={action('secondary')}>Add your data</Link>
          </div>
        </div>
        <SeriesFigure points={DRAWING} caption="A drawing, not your data" className="hidden lg:col-span-5 lg:block" />
      </div>
      <section>
        <h2 className="sr-only">What this page will show</h2>
        <ul className="grid gap-x-10 gap-y-8 md:grid-cols-3">
          {WILL_SHOW.map(([title, text]) => (
            <li key={title} className="border-t border-ink pt-4">
              <h3 className="heading-display text-2xl">{title}</h3>
              <p className="mt-2 max-w-sm leading-relaxed text-ink-mute">{text}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}

const WILL_SHOW = [
  ['What changed', 'The newest whole week or month is compared with the ones before it. A move outside the usual range stands at the top.'],
  ['Where it came from', 'One press splits the change by the parts your data has, such as region or product, and tries to prove the result wrong.'],
  ['The query behind it', 'Every figure opens to the SQL it came from, so you can check it yourself.'],
] as const

/** The same shape as the page, so the headline lands where the grey bars were. */
function BriefSkeleton() {
  const bar = 'animate-pulse bg-ink/10 motion-reduce:animate-none'
  return (
    <div className="space-y-12 md:space-y-16" aria-busy="true">
      <div className="grid items-end gap-x-10 gap-y-8 border-b border-ink pb-10 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <p className="text-sm text-ink-mute">Getting the latest figures</p>
          <div className={cn(bar, 'mt-4 h-10 w-full sm:h-14')} />
          <div className={cn(bar, 'mt-3 h-10 w-3/4 sm:h-14')} />
          <div className={cn(bar, 'mt-7 h-5 w-full max-w-md')} />
          <div className={cn(bar, 'mt-7 h-10 w-52')} />
          <WakingNotice pending className="mt-6" />
        </div>
        <div className={cn(bar, 'hidden h-80 lg:col-span-5 lg:block')} />
      </div>
      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => <div key={i} className={cn(bar, 'h-40')} />)}
      </div>
    </div>
  )
}
