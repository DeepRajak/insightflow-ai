'use client'

import Link from 'next/link'
import { useState } from 'react'

import { ENOUGH_TO_FILTER, ListTools, NoMatch } from '@/components/brief/list-tools'
import { NeedsData } from '@/components/brief/needs-data'
import { StartInvestigationDialog } from '@/components/investigation/start-dialog'
import { VERDICT, VerdictStamp } from '@/components/investigation/verdict'
import { action } from '@/components/shared/action'
import { LoadError } from '@/components/shared/load-error'
import { PageHead } from '@/components/shared/page-head'
import { WakingNotice } from '@/components/shared/waking'
import { useDatasets } from '@/hooks/use-datasets'
import { isWorking, useInvestigations } from '@/hooks/use-investigations'
import type { InvestigationSummary } from '@/lib/api'
import { relativeTime } from '@/lib/utils'

const resultOf = (i: InvestigationSummary) => i.verdict ?? (i.status === 'failed' ? 'failed' : 'working')
const RESULTS: Record<string, string> = {
  solid: VERDICT.solid.label,
  caution: VERDICT.caution.label,
  noise: VERDICT.noise.label,
  flat: VERDICT.flat.label,
  failed: 'Did not finish',
  working: 'Working',
}

export default function InvestigationsPage() {
  const { data, isLoading, isError, refetch } = useInvestigations()
  const { data: datasets } = useDatasets()
  const names = new Map(datasets?.map((d) => [d.id, d.name]))
  const noData = datasets?.every((d) => d.eda_status !== 'done') ?? false

  return (
    <div>
      <PageHead
        title="Investigations"
        actions={
          Boolean(data?.length) && (
            <StartInvestigationDialog>
              <button type="button" className={action()}>New investigation</button>
            </StartInvestigationDialog>
          )
        }
      >
        What changed, where it came from, and what it turned out to be.
      </PageHead>

      {isLoading ? (
        <div className="pt-6" aria-busy="true" aria-label="Loading your investigations">
          {[0, 1, 2].map((i) => (
            <div key={i} className="border-b border-ink/20 py-6">
              <div className="h-7 w-full max-w-2xl animate-pulse bg-ink/10 motion-reduce:animate-none" />
              <div className="mt-3 h-4 w-48 animate-pulse bg-ink/10 motion-reduce:animate-none" />
            </div>
          ))}
          <WakingNotice pending className="mt-6" />
        </div>
      ) : isError && !data ? (
        <div className="pt-8"><LoadError what="your investigations" onRetry={() => refetch()} /></div>
      ) : data?.length ? (
        <List items={data} names={names} />
      ) : (
        <div className="grid gap-x-14 gap-y-10 pt-10 lg:grid-cols-12">
          <div className="lg:col-span-6">
            <h2 className="heading-display text-3xl">None yet</h2>
            <p className="mt-3 max-w-lg leading-relaxed text-ink-mute">
              Pick a measure, such as revenue, and a week or month. In about half a minute you get a page that says how
              much it changed, which part of the business it came from, and what was done to prove that wrong.
            </p>
            {noData ? (
              <NeedsData className="mt-6" />
            ) : (
              <StartInvestigationDialog>
                <button type="button" className={action('primary', 'mt-6')}>Start an investigation</button>
              </StartInvestigationDialog>
            )}
          </div>
          <div className="self-start border border-ink bg-paper-card p-6 lg:col-span-6">
            <p className="text-sm text-ink-mute">What one finds, from a made-up shop</p>
            <p className="heading-display mt-3 text-2xl">
              Revenue fell 12.6% in the week of 14 Dec 2026. West / Trail Pack fell by more than the total.
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2">
              <VerdictStamp verdict="solid" />
              <Link href="/example" className={action('quiet')}>Read an example</Link>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function List({ items, names }: { items: InvestigationSummary[]; names: Map<string, string> }) {
  const [search, setSearch] = useState('')
  const [result, setResult] = useState('')
  const [dataset, setDataset] = useState('')
  const wanted = search.trim().toLowerCase()
  const shown = items.filter(
    (i) =>
      (!wanted || `${i.title} ${i.outcome ?? ''} ${names.get(i.dataset_id) ?? ''} ${i.started_by ?? ''}`.toLowerCase().includes(wanted)) &&
      (!result || resultOf(i) === result) &&
      (!dataset || i.dataset_id === dataset),
  )
  const results = Object.keys(RESULTS).filter((r) => items.some((i) => resultOf(i) === r))
  const used = [...new Set(items.map((i) => i.dataset_id))]
  const people = new Set(items.map((i) => i.started_by).filter(Boolean))

  return (
    <>
      {items.length >= ENOUGH_TO_FILTER && (
        <div className="pt-6">
          <ListTools
            search={search}
            onSearch={setSearch}
            hint="Revenue, West, a dataset"
            shown={shown.length}
            total={items.length}
            choices={[
              ...(results.length > 1
                ? [{ label: 'Result', value: result, onChange: setResult, options: [{ value: '', label: 'Any' }, ...results.map((r) => ({ value: r, label: RESULTS[r] }))] }]
                : []),
              ...(used.length > 1
                ? [{ label: 'Dataset', value: dataset, onChange: setDataset, options: [{ value: '', label: 'All' }, ...used.map((id) => ({ value: id, label: names.get(id) ?? 'A dataset' }))] }]
                : []),
            ]}
          />
        </div>
      )}
      {!shown.length && (
        <NoMatch onClear={() => { setSearch(''); setResult(''); setDataset('') }} />
      )}
      <ul>
        {shown.map((i) => (
          <li key={i.id} className="border-b border-ink/20">
            <Link
              href={`/investigations/${i.id}`}
              className="group grid gap-x-8 gap-y-3 py-6 focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink md:grid-cols-[1fr_9rem_7rem] md:items-baseline"
            >
              <span className="min-w-0">
                <span className="heading-display block max-w-3xl break-words text-2xl decoration-1 underline-offset-4 group-hover:underline">{i.title}</span>
                {i.outcome && <span className="mt-1.5 line-clamp-2 max-w-3xl break-words leading-relaxed">Turned out to be: {i.outcome}</span>}
                <span className="mt-1 block text-sm text-ink-mute">
                  {[names.get(i.dataset_id), people.size > 1 && i.started_by && `started by ${i.started_by}`].filter(Boolean).join(', ')}
                </span>
              </span>
              <span className="flex items-center gap-4 text-sm md:contents">
                <span>
                  {i.verdict ? (
                    <VerdictStamp verdict={i.verdict} />
                  ) : (
                    <span className={isWorking(i.status) ? 'text-ink-mute' : 'font-medium'}>{RESULTS[resultOf(i)]}</span>
                  )}
                </span>
                <span className="text-ink-mute md:text-right">{relativeTime(i.created_at)}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  )
}
