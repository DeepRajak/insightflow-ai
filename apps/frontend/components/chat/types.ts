import type { AIQueryResponse } from '@/lib/api'

/** One question and what came of it. */
export interface Turn {
  id: string
  question: string
  askedAt: number
  /** `writing`: the figures are in and the sentence about them is still being written. */
  state: 'waiting' | 'writing' | 'done' | 'failed' | 'stopped'
  answer?: AIQueryResponse
  problem?: string
}
