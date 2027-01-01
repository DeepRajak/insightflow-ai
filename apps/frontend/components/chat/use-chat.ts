'use client'

import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useMemo } from 'react'

import { workspaceKey } from '@/hooks/poll'
import { useAsked } from '@/hooks/use-queries'
import { api, ApiError, isDemo } from '@/lib/api'
import { parseTime } from '@/lib/utils'
import type { Turn } from './types'

interface Thread {
  turns: Turn[]
  /** Questions from before this are out of the conversation. */
  startedAt: number
}

const EMPTY: Thread = { turns: [], startedAt: 0 }
const HOUR = 60 * 60_000

/** How many earlier answers the AI is reminded of, for questions such as "and by region?". */
const REMEMBERED = 3

/** How long the final sentence may take, in ms, before the plain one that came with the table is shown. */
const WORDING_PATIENCE = 30_000

/** Requests on their way, by turn. A question goes on when its page is left, and can be stopped from any other. */
const running = new Map<string, AbortController>()

const keyOf = (datasetId: string) => ['chat', workspaceKey(), datasetId]

export const usedUpText = (limit: number) =>
  `Today's ${limit.toLocaleString('en-US')} AI calls are used up. They reset at midnight UTC. SQL, dashboards and investigations still work.`

/** A 429 also means "too many at once", which passes in a minute. Only the count tells them apart. */
async function problemOf(error: unknown, qc: QueryClient): Promise<string> {
  if (!(error instanceof ApiError)) return 'The question did not go through. Try again.'
  if (error.status === 429) {
    const usage = await qc.fetchQuery({ queryKey: ['queries', 'usage'], queryFn: api.queries.usage, staleTime: 0 }).catch(() => null)
    // A demo gets fewer, and then the server's own sentence says why.
    if (usage && usage.used >= usage.limit && !isDemo()) return usedUpText(usage.limit)
  }
  return error.message
}

async function ask(qc: QueryClient, datasetId: string, turn: Turn, said: Array<{ role: string; content: string }>) {
  // Kept from the start: signing out or changing workspace meanwhile changes what keyOf gives.
  const key = keyOf(datasetId)
  const put = (part: Partial<Turn>) =>
    qc.setQueryData<Thread>(key, (thread) =>
      thread && { ...thread, turns: thread.turns.map((t) => (t.id === turn.id ? { ...t, ...part } : t)) })
  const stop = new AbortController()
  running.set(turn.id, stop)
  try {
    const answer = await api.queries.ai(
      { dataset_id: datasetId, question: turn.question, conversation_history: said, staged: true },
      stop.signal,
    )
    const writing = answer.evidence?.wording === 'pending'
    put({ state: writing ? 'writing' : 'done', answer })
    void qc.invalidateQueries({ queryKey: ['queries'] })
    if (writing) {
      // The sentence that came with the table is already right, so it stays if a better one does not come.
      const late = new AbortController()
      const timer = setTimeout(() => late.abort(), WORDING_PATIENCE)
      const written = await api.queries.wording(answer.query_id, late.signal).catch(() => answer)
      clearTimeout(timer)
      put({ state: 'done', answer: written })
    }
  } catch (error) {
    if (stop.signal.aborted) put({ state: 'stopped' })
    else put({ state: 'failed', problem: await problemOf(error, qc) })
  } finally {
    running.delete(turn.id)
  }
}

/**
 * The conversation about one dataset. It lives in the query cache, so it survives moving between
 * pages and is gone after signing out. After a reload the server's copy of it is shown.
 */
export function useChat(datasetId: string) {
  const qc = useQueryClient()
  const { data: thread } = useQuery<Thread>({
    queryKey: keyOf(datasetId),
    enabled: false,
    initialData: EMPTY,
    staleTime: Infinity,
    gcTime: Infinity,
  })
  const asked = useAsked(datasetId)

  const [earlier, turns] = useMemo(() => {
    const here = new Set(thread.turns.map((t) => t.answer?.query_id))
    const all: Turn[] = [
      ...(asked.data ?? [])
        .filter((a) => !here.has(a.query_id))
        .map((a): Turn => ({ id: a.query_id, question: a.question, askedAt: parseTime(a.asked_at).getTime(), state: 'done', answer: a })),
      ...thread.turns,
    ]
    // After a reload the last hour is still the same conversation. Anything older has to be opened.
    const from = Math.max(thread.startedAt, asked.dataUpdatedAt - HOUR)
    return [all.filter((t) => t.askedAt <= from), all.filter((t) => t.askedAt > from)]
  }, [thread, asked.data, asked.dataUpdatedAt])

  const busy = turns.some((t) => t.state === 'waiting')

  function start(turn: Turn, before: Turn[], change: (thread: Thread) => Turn[]) {
    const said = before.flatMap((t) => (t.answer ? [t] : [])).slice(-REMEMBERED).flatMap((t) => [
      { role: 'user', content: t.question },
      { role: 'assistant', content: t.answer?.insight ?? '' },
    ])
    qc.setQueryData<Thread>(keyOf(datasetId), (t = EMPTY) => ({ ...t, turns: change(t) }))
    void ask(qc, datasetId, turn, said)
  }

  return {
    turns,
    earlier,
    busy,
    loading: asked.isPending,
    historyFailed: asked.isError,
    reloadHistory: () => void asked.refetch(),
    /** Returns the id of the new turn, or null when there was nothing to send. */
    send(question: string): string | null {
      const text = question.trim()
      if (!text || busy) return null
      const turn: Turn = { id: `t${Date.now()}`, question: text, askedAt: Date.now(), state: 'waiting' }
      start(turn, turns, (t) => [...t.turns, turn])
      return turn.id
    },
    /** Ask the same thing again, in the same place. */
    again(turn: Turn) {
      if (busy) return
      const fresh: Turn = { id: turn.id, question: turn.question, askedAt: Date.now(), state: 'waiting' }
      start(fresh, turns.slice(0, turns.findIndex((t) => t.id === turn.id)), (t) => t.turns.map((x) => (x.id === turn.id ? fresh : x)))
    },
    remove(turn: Turn) {
      qc.setQueryData<Thread>(keyOf(datasetId), (t = EMPTY) => ({ ...t, turns: t.turns.filter((x) => x.id !== turn.id) }))
    },
    stop() {
      for (const t of turns) if (t.state === 'waiting') running.get(t.id)?.abort()
    },
    startOver() {
      qc.setQueryData<Thread>(keyOf(datasetId), (t = EMPTY) => ({
        // Questions without an answer say nothing once the conversation is over.
        turns: t.turns.filter((x) => x.answer),
        startedAt: Date.now(),
      }))
    },
  }
}
