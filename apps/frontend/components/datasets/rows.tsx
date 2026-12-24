'use client'

import dynamic from 'next/dynamic'
import Link from 'next/link'
import { useMemo } from 'react'

import { action } from '@/components/shared/action'
import { useDatasetPreview } from '@/hooks/use-datasets'
import type { DatasetDetail } from '@/lib/api'
import { Near, PartError, Section } from './section'

const PAGE = 10
const MOST = 100
const TALLEST = 420

// From its own file, not the charts barrel, which brings a chart library along.
const DataTable = dynamic(() => import('@/components/charts/data-table').then((m) => m.DataTable), { loading: () => <Waiting /> })

const Waiting = () => <div className="animate-pulse bg-ink/5 motion-reduce:animate-none" aria-hidden />

/** The first rows. The request and the table's script wait until this is close to the screen. */
export function Rows({ id, name, total, status }: { id: string; name: string; total: number; status: DatasetDetail['eda_status'] }) {
  // The header and the rows of one page, up to where the table scrolls, and the pager below.
  const height = Math.min(TALLEST, 42 + 37 * Math.min(PAGE, total)) + (total > PAGE ? 48 : 0)
  return (
    <Section
      id="data" title="The data"
      note={(
        <span className="flex flex-wrap items-center gap-x-5">
          {total > MOST && `The first ${MOST} of ${total.toLocaleString('en-US')} rows`}
          {status === 'done' && <Link href={`/datasets/${id}/sql`} className={action('small', 'my-1')}>Write SQL</Link>}
        </span>
      )}
    >
      <div className="grid grid-cols-1" style={{ minHeight: height }}>
        <Near className="grid grid-cols-1" waiting={<Waiting />}><Table id={id} name={name} status={status} /></Near>
      </div>
    </Section>
  )
}

function Table({ id, name, status }: { id: string; name: string; status: DatasetDetail['eda_status'] }) {
  const { data, isError, isFetching, refetch } = useDatasetPreview(id, status === 'done')
  // Held on to, because new arrays on every render would make the table start over.
  const columns = useMemo(() => Object.keys(data?.rows[0] ?? {}), [data])
  const rows = useMemo(() => (data?.rows ?? []).map((r) => Object.values(r)), [data])
  if (data) return <DataTable columns={columns} rows={rows} pageSize={PAGE} maxHeight={TALLEST} label={`First rows of ${name}`} />
  if (status === 'failed') return <p className="text-ink-mute">The rows show here again after the next good load.</p>
  if (status === 'done' && isError && !isFetching) return <PartError what="the rows" onRetry={() => refetch()} />
  return <Waiting />
}
