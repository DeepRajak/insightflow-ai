import type { AIQueryResponse } from '@/lib/api'

export type ChatMessage =
  | { id: string; role: 'user'; text: string; ts: number }
  | { id: string; role: 'assistant'; payload: AIQueryResponse; ts: number }

export interface ChatSuggestion {
  label: string
  question: string
}
