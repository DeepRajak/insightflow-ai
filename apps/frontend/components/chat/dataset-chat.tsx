'use client'

import Link from 'next/link'

import { action } from '@/components/shared/action'
import { LoadError } from '@/components/shared/load-error'
import { WakingNotice } from '@/components/shared/waking'
import { isReading, useDataset } from '@/hooks/use-datasets'
import { ChatPanel } from './chat-panel'

/** The conversation about one dataset, from the moment only its id is known. */
export function DatasetChat({ id }: { id: string }) {
  const { data, isError, refetch } = useDataset(id)

  if (!data && isError) return <LoadError what="this dataset" onRetry={() => void refetch()} />
  if (!data) return <ChatSkeleton />
  if (data.eda_status !== 'done') {
    const reading = isReading(data)
    return (
      <div role="status" className="max-w-lg py-4">
        <p className="font-medium">{reading ? 'This dataset is still being read.' : 'This dataset could not be read.'}</p>
        <p className="mt-1 leading-relaxed text-ink-mute">
          {reading ? 'It usually takes less than a minute, and this page opens by itself.' : 'Its page says what went wrong and how to try again.'}
        </p>
        {!reading && <Link href={`/datasets/${id}`} className={action('secondary', 'mt-4')}>Open the dataset</Link>}
      </div>
    )
  }
  return <ChatPanel key={id} dataset={data} />
}

/** As tall as an empty chat, so the page does not grow when it arrives. */
export function ChatSkeleton() {
  return (
    <div className="min-h-[calc(100dvh-18rem)] space-y-4 py-4 sm:py-8">
      <WakingNotice pending />
      <div aria-hidden className="max-w-3xl space-y-4 motion-safe:animate-pulse">
        <div className="h-6 w-2/3 bg-ink/10" />
        <div className="h-12 bg-ink/5" />
        <div className="h-32 bg-ink/5" />
      </div>
    </div>
  )
}
