'use client'

import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

import { ApiError, type DatasetDetail } from '@/lib/api'
import { useRunAIQuery } from '@/hooks/use-queries'

import { AssistantMessage } from './assistant-message'
import { ChatInput } from './chat-input'
import { EmptyChat } from './empty-chat'
import { ThinkingIndicator } from './thinking-indicator'
import { UserMessage } from './user-message'
import type { ChatMessage } from './types'

interface Props {
  dataset: DatasetDetail
}

export function ChatPanel({ dataset }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const scrollRef = useRef<HTMLDivElement>(null)
  const ai = useRunAIQuery()

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages, ai.isPending])

  function send(text: string) {
    if (!text.trim() || ai.isPending) return
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      text,
      ts: Date.now(),
    }
    setMessages((m) => [...m, userMsg])

    // Build conversation history: last 3 turn pairs (Q+A) for context
    const history = messages.slice(-6).map((m) =>
      m.role === 'user'
        ? { role: 'user', content: m.text }
        : { role: 'assistant', content: m.payload.insight ?? '' },
    )

    ai.mutate(
      { dataset_id: dataset.id, question: text, conversation_history: history },
      {
        onSuccess: (payload) => {
          setMessages((m) => [
            ...m,
            { id: `a-${Date.now()}`, role: 'assistant', payload, ts: Date.now() },
          ])
        },
        onError: (err) => {
          toast.error(err instanceof ApiError ? err.message : 'AI request failed')
        },
      },
    )
  }

  return (
    <div className="flex h-full flex-col">
      {/* Scrollable chat history */}
      <div ref={scrollRef} className="flex-1 space-y-6 overflow-y-auto pr-2">
        {messages.length === 0 ? (
          <EmptyChat dataset={dataset} onPick={send} />
        ) : (
          messages.map((m) =>
            m.role === 'user' ? (
              <UserMessage key={m.id} text={m.text} ts={m.ts} />
            ) : (
              <AssistantMessage key={m.id} payload={m.payload} onFollowup={send} ts={m.ts} />
            ),
          )
        )}
        {ai.isPending && <ThinkingIndicator />}
      </div>

      {/* Sticky input dock */}
      <div className="sticky bottom-0 mt-6 border-t border-foreground/20 bg-background pt-4">
        <ChatInput onSubmit={send} disabled={ai.isPending} />
        <p className="mt-2 text-center font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          Press <span className="text-foreground">↵</span> to send · responses ground in your{' '}
          <span className="text-foreground">{dataset.name}</span> dataset
        </p>
      </div>
    </div>
  )
}
