'use client'

import { ChevronDown } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { preloadCharts } from '@/components/charts'
import { action } from '@/components/shared/action'
import { useAIUsage } from '@/hooks/use-queries'
import type { DatasetDetail } from '@/lib/api'
import { cn, relativeTime } from '@/lib/utils'
import { AssistantMessage } from './assistant-message'
import { ChatInput } from './chat-input'
import { ColumnsAside } from './columns-aside'
import { EmptyChat } from './empty-chat'
import { FailedQuestion } from './failed-question'
import { rememberDataset } from './last-dataset'
import { ThinkingIndicator } from './thinking-indicator'
import type { Turn } from './types'
import { usedUpText, useChat } from './use-chat'

/** With a mouse the box is ready to type in. On a phone that would open the keyboard over the page. */
const hasMouse = () => window.matchMedia('(pointer: fine)').matches

const headingId = (turn: Pick<Turn, 'id'>) => `asked-${turn.id}`

/** The height a phone keyboard covers. iPhones slide it over the page, others make the page shorter themselves. */
function useCovered(): number {
  const [covered, setCovered] = useState(0)
  useEffect(() => {
    const view = window.visualViewport
    if (!view) return
    const measure = () => {
      const hidden = document.documentElement.clientHeight - view.height - view.offsetTop
      // Less than this is the address bar moving. A page someone zoomed into is left alone.
      setCovered(view.scale > 1.01 || hidden < 80 ? 0 : Math.round(hidden))
    }
    view.addEventListener('resize', measure)
    view.addEventListener('scroll', measure)
    return () => {
      view.removeEventListener('resize', measure)
      view.removeEventListener('scroll', measure)
    }
  }, [])
  return covered
}

/** Said once by screen readers, when there is something new. */
function announcement(turn: Turn | undefined): string {
  if (!turn) return ''
  if (turn.state === 'done') return turn.answer?.insight ?? ''
  if (turn.state === 'failed') return `No answer. ${turn.problem}`
  if (turn.state === 'stopped') return 'Stopped.'
  return 'Working on your question.'
}

export function ChatPanel({ dataset }: { dataset: DatasetDetail }) {
  const chat = useChat(dataset.id)
  const { turns, earlier, busy } = chat
  const { data: usage } = useAIUsage()
  const covered = useCovered()
  const box = useRef<HTMLTextAreaElement>(null)
  const [text, setText] = useState('')
  /** The last question asked while this page was open. */
  const [asked, setAsked] = useState<string | null>(null)
  const last = turns[turns.length - 1]

  useEffect(() => {
    if (hasMouse()) box.current?.focus({ preventScroll: true })
    rememberDataset(dataset.id)
  }, [dataset.id])

  // Coming back to a conversation opens it at the last question, unless reading has begun.
  const opened = useRef(false)
  const { loading } = chat
  useEffect(() => {
    if (opened.current || loading) return
    opened.current = true
    if (last && window.scrollY < 10) document.getElementById(headingId(last))?.scrollIntoView({ block: 'start' })
  }, [loading, last])

  // A new question goes to the top of the screen. Its answer opens below it, and nothing moves by itself after that.
  useEffect(() => {
    if (!asked) return
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    document.getElementById(headingId({ id: asked }))?.scrollIntoView({ block: 'start', behavior: still ? 'auto' : 'smooth' })
  }, [asked])

  function send(question: string): boolean {
    const id = chat.send(question)
    if (!id) return false
    opened.current = true
    setAsked(id)
    preloadCharts()
    if (hasMouse()) box.current?.focus({ preventScroll: true })
    else box.current?.blur()
    return true
  }

  function edit(turn: Turn) {
    setText(turn.question)
    chat.remove(turn)
    box.current?.focus()
  }

  /** A name from the list beside the conversation goes where the question is being typed. */
  function insert(words: string) {
    setText((now) => (now.trim() ? `${now.trimEnd()} ${words}` : words))
    box.current?.focus()
  }

  return (
    <div className="gap-x-12 lg:grid lg:grid-cols-[minmax(0,1fr)_15rem]">
      <div className="flex min-h-[calc(100dvh-18rem)] min-w-0 flex-col">
        <div className="flex-1 pb-10">
          {chat.historyFailed && (
            <p className="mb-6 flex flex-wrap items-center gap-x-4 text-sm text-ink-mute">
              Your earlier questions did not load.
              <button type="button" onClick={chat.reloadHistory} className={action('quiet', 'min-h-10')}>Load them</button>
            </p>
          )}
          {earlier.length > 0 && <Earlier turns={earlier} dataset={dataset} />}

          {loading && !turns.length ? (
            <div role="status" className="max-w-3xl space-y-4 py-4 sm:py-8">
              <span className="sr-only">Loading your questions</span>
              <div className="h-6 w-2/3 bg-ink/10 motion-safe:animate-pulse" />
              <div className="h-12 bg-ink/5 motion-safe:animate-pulse" />
              <div className="h-32 bg-ink/5 motion-safe:animate-pulse" />
            </div>
          ) : !turns.length ? (
            <EmptyChat dataset={dataset} onPick={send} disabled={busy} />
          ) : (
            <ol className="space-y-12">
              {turns.map((turn) => (
                <li
                  key={turn.id}
                  // Room below the newest question, so it can reach the top of the screen before its answer is there.
                  className={cn(turn === last && turn.id === asked && 'min-h-[calc(100dvh-17rem)]')}
                >
                  <h2 id={headingId(turn)} className="mb-3 max-w-3xl scroll-mt-24 break-words text-lg font-medium">
                    {turn.question}
                  </h2>
                  {turn.state === 'waiting' ? (
                    <ThinkingIndicator since={turn.askedAt} />
                  ) : turn.answer ? (
                    <AssistantMessage turn={{ ...turn, answer: turn.answer }} dataset={dataset} onAsk={turn === last ? send : undefined} busy={busy} />
                  ) : (
                    <FailedQuestion turn={turn} datasetId={dataset.id} busy={busy} onAgain={() => { chat.again(turn); setAsked(turn.id) }} onEdit={() => edit(turn)} />
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>

        <p role="status" className="sr-only">{announcement(turns.find((t) => t.id === asked))}</p>

        <div
          className="sticky z-20 border-t border-ink bg-background pb-[max(1rem,env(safe-area-inset-bottom))] pt-3"
          style={{ bottom: covered }}
        >
          {usage && usage.used >= usage.limit && last?.state !== 'failed' && <p className="mb-3 text-sm">{usedUpText(usage.limit)}</p>}
          <ChatInput
            box={box}
            label={`${turns.length ? 'Ask more about' : 'Ask about'} ${dataset.name}`}
            value={text}
            onChange={setText}
            onSend={() => { if (send(text)) setText('') }}
            busy={busy}
            onStop={chat.stop}
          />
          {turns.some((t) => t.answer) && (
            // Hidden rather than removed while waiting, so the box does not move under the pointer.
            <p className={cn('flex flex-wrap items-center gap-x-3 text-sm text-ink-mute', busy && 'invisible')}>
              <span className="hidden sm:inline">The next question can refer to the last answers.</span>
              <button type="button" onClick={() => { chat.startOver(); box.current?.focus() }} className={action('quiet', 'min-h-10')}>
                Start a new conversation
              </button>
            </p>
          )}
        </div>
      </div>
      <ColumnsAside dataset={dataset} onPick={insert} />
    </div>
  )
}

/** Older questions, folded. Each opens where it is, without asking anything again. */
function Earlier({ turns, dataset }: { turns: Turn[]; dataset: DatasetDetail }) {
  return (
    <details className="group mb-8 border-y border-ink/20">
      <summary className="flex min-h-12 cursor-pointer list-none items-center gap-2 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink [&::-webkit-details-marker]:hidden">
        <ChevronDown className="h-4 w-4 transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden />
        Earlier questions ({turns.length})
      </summary>
      <ul className="border-t border-ink/20">
        {[...turns].reverse().map((t) => <EarlierQuestion key={t.id} turn={t} dataset={dataset} />)}
      </ul>
    </details>
  )
}

function EarlierQuestion({ turn, dataset }: { turn: Turn; dataset: DatasetDetail }) {
  const [open, setOpen] = useState(false)
  return (
    <li className="border-b border-ink/10 last:border-0">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex min-h-12 w-full items-baseline justify-between gap-6 py-3 text-left hover:underline hover:decoration-ink/40 hover:underline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink"
      >
        <span className="min-w-0 break-words">{turn.question}</span>
        <span className="shrink-0 text-sm text-ink-mute">{relativeTime(new Date(turn.askedAt).toISOString())}</span>
      </button>
      {open && turn.answer && <div className="pb-5"><AssistantMessage turn={{ ...turn, answer: turn.answer }} dataset={dataset} /></div>}
    </li>
  )
}
