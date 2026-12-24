'use client'

import { Loader2, MessageSquare, RefreshCw, Search } from 'lucide-react'
import Link from 'next/link'

import { StartInvestigationDialog } from '@/components/investigation/start-dialog'
import { action } from '@/components/shared/action'
import { PageHead } from '@/components/shared/page-head'
import { isReading, useReload } from '@/hooks/use-datasets'
import type { DatasetDetail } from '@/lib/api'
import { relativeTime } from '@/lib/utils'
import { askAbout, count, fullDate, hasFigures, sourceOf } from './facts'
import { KeptLine } from './kept-line'
import { NewerFile } from './newer-file'
import { Schedule } from './schedule'

/** What this is, how fresh it is, and the two things people come here to do. */
export function DatasetHeader({ data, canEdit }: { data: DatasetDetail; canEdit: boolean }) {
  const { id } = data
  const reload = useReload(id)
  const reading = isReading(data)
  const ready = data.eda_status === 'done'
  const loaded = hasFigures(data)
  const { icon: Icon, name: kind, connected } = sourceOf(data)
  const covers = data.kpis?.find((k) => k.label === 'Period')?.value
  const size = data.row_count != null && `${count(data.row_count, 'row')} and ${count(data.col_count ?? 0, 'column')}`
  const span = covers ? `, ${covers}` : data.newest_date ? `, up to ${fullDate(data.newest_date)}` : ''

  return (
    <div className="space-y-5">
      <PageHead
        title={data.name}
        back={{ href: '/datasets', label: 'Datasets' }}
        actions={loaded && (
          <>
            {ready ? (
              <Link href={askAbout(id)} className={action()}><MessageSquare className="h-4 w-4" aria-hidden /> Ask a question</Link>
            ) : (
              <button type="button" disabled className={action()}><MessageSquare className="h-4 w-4" aria-hidden /> Ask a question</button>
            )}
            {data.pulse?.period && (
              <StartInvestigationDialog datasetId={id}>
                <button type="button" disabled={!ready} className={action('secondary')}><Search className="h-4 w-4" aria-hidden /> Investigate a change</button>
              </StartInvestigationDialog>
            )}
          </>
        )}
      >
        <Icon className="mr-2 inline-block h-5 w-5 align-[-0.2em]" aria-hidden />
        <span className="tabular">{kind}{size && `, ${size}`}{span}.</span>{' '}
        <span role="status">
          {reading && loaded ? (
            <span className="text-ink">
              <Loader2 className="mr-1.5 inline-block h-4 w-4 animate-spin align-[-0.15em] motion-reduce:animate-none" aria-hidden />
              Reading the data now, so what you see may still change.
            </span>
          ) : loaded ? `Loaded ${relativeTime(data.last_refreshed)}.` : `Added ${relativeTime(data.created_at)}.`}
        </span>
      </PageHead>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-3 text-sm">
        <Schedule data={data} canEdit={canEdit} />
        {loaded && canEdit && connected && (
          <button type="button" disabled={reading || reload.isPending} onClick={() => reload.mutate()} className={action('small')}>
            <RefreshCw className="h-4 w-4" aria-hidden /> Load the latest rows
          </button>
        )}
        {loaded && canEdit && !connected && !data.is_sample && <NewerFile id={id} disabled={reading} />}
      </div>
      {loaded && <KeptLine id={id} here className="!mt-3 text-sm" />}
    </div>
  )
}
