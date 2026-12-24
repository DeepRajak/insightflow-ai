import results from '@/lib/accuracy.json'

export type Outcomes = Record<'tried' | 'found' | 'partly' | 'doubted' | 'missed' | 'wrong', number>

const KEYS = ['tried', 'found', 'partly', 'doubted', 'missed', 'wrong'] as const

/** Changes worth at least 5% of the shop's sales. */
export function bigChanges(): Outcomes {
  const some = results.engine.by_weight.filter((b) => b.from >= 0.05)
  return Object.fromEntries(KEYS.map((k) => [k, some.reduce((sum, b) => sum + b[k], 0)])) as Outcomes
}
