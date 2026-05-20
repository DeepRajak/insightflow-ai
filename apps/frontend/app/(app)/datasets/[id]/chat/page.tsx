'use client'

import { use } from 'react'
import Link from 'next/link'
import { ArrowLeft, MessageSquare } from 'lucide-react'

import { ChatPanel } from '@/components/chat'
import { useDataset } from '@/hooks/use-datasets'

export default function ChatPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { data: dataset, isLoading } = useDataset(id)

  if (isLoading) return <ChatSkeleton />
  if (!dataset) {
    return (
      <div className="space-y-4">
        <BackLink id={id} />
        <p className="font-mono text-xs uppercase tracking-[0.18em] text-muted-foreground">
          Dataset not found.
        </p>
      </div>
    )
  }

  if (dataset.eda_status !== 'done') {
    return (
      <div className="space-y-6">
        <BackLink id={id} />
        <article className="border border-foreground/20 bg-paper-card p-8 text-center">
          <span className="eyebrow">Not yet ready</span>
          <h1 className="mt-2 font-serif text-3xl font-light italic" style={{ fontVariationSettings: '"opsz" 144' }}>
            Still composing the dataset.
          </h1>
          <p className="mx-auto mt-4 max-w-md font-serif text-base italic text-muted-foreground">
            We&apos;re cleaning, profiling, and writing the semantic layer. Please return when the
            status reads <span className="text-vermillion">ready</span>.
          </p>
        </article>
      </div>
    )
  }

  return (
    <div className="flex h-[calc(100vh-8rem)] flex-col gap-6">
      {/* Editorial masthead */}
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-foreground/20 pb-4">
        <div>
          <BackLink id={id} />
          <div className="mt-2 flex items-center gap-3">
            <span className="font-serif text-2xl italic text-vermillion" aria-hidden>
              ¶
            </span>
            <div>
              <span className="eyebrow">Conversation · {dataset.name}</span>
              <h1
                className="mt-1 font-serif text-3xl font-light leading-tight tracking-tightest sm:text-4xl"
                style={{ fontVariationSettings: '"opsz" 144' }}
              >
                Ask, and the data{' '}
                <span className="italic text-vermillion">will answer</span>.
              </h1>
            </div>
          </div>
        </div>

        <div className="hidden items-center gap-2 sm:flex">
          <MessageSquare className="h-4 w-4 text-muted-foreground" />
          <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            Multi-turn · Cached · Grounded
          </span>
        </div>
      </header>

      <ChatPanel dataset={dataset} />
    </div>
  )
}

function BackLink({ id }: { id: string }) {
  return (
    <Link
      href={`/datasets/${id}`}
      className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground transition-colors hover:text-vermillion"
    >
      <ArrowLeft className="h-3 w-3" /> Back to dataset
    </Link>
  )
}

function ChatSkeleton() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <div className="h-3 w-32 animate-pulse bg-foreground/10" />
        <div className="h-10 w-2/3 animate-pulse bg-foreground/10" />
      </div>
      <div className="space-y-4">
        <div className="h-24 animate-pulse border border-foreground/10 bg-paper-soft" />
        <div className="h-32 animate-pulse border border-foreground/10 bg-paper-soft" />
      </div>
    </div>
  )
}
