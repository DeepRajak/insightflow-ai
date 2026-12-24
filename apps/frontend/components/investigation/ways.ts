import type { Alternatives, OtherWay } from '@/lib/api'
import { formatChange } from '@/lib/utils'

export interface Ways {
  /** The other ways, smallest change first. */
  others: OtherWay[]
  /** The way the headline itself was worked out. */
  main: OtherWay | null
  direction: 'up' | 'down'
  /** How many of the others point the way of the headline. */
  agree: number
}

const isMain = (w: OtherWay) => w.baseline === 'previous' && w.records === 'all' && w.basis === 'total'
const same = (a: number, b: number) => Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b))

/**
 * Older results list all eighteen combinations, though many are one calculation under another name:
 * leaving out the largest records when none is that large, or an average per day when all periods have
 * as many days. Those are left out here. A newer server has done that already.
 */
export function otherWays(found: Alternatives): Ways {
  const { ways, choices } = found
  let main = found.main ?? null
  let others = ways
  if (found.main === undefined) {
    const rank = (w: OtherWay) =>
      (['basis', 'records', 'baseline'] as const).reduce((n, kind) => n * 10 + Object.keys(choices[kind]).indexOf(w[kind]), 0)
    const kept: OtherWay[] = []
    // The plainest wording of each calculation comes first, and that one stays.
    for (const w of [...ways].sort((a, b) => rank(a) - rank(b))) {
      if (!kept.some((k) => same(k.change_pct, w.change_pct))) kept.push(w)
    }
    main = kept.find(isMain) ?? null
    others = kept.filter((w) => w !== main).sort((a, b) => a.change_pct - b.change_pct)
  }
  const told = main ?? others.find((w) => w.agrees)
  return {
    others,
    main,
    direction: found.direction ?? ((told?.change_pct ?? 0) > 0 ? 'up' : 'down'),
    agree: others.filter((w) => w.agrees).length,
  }
}

/** "Worked out 6 other ways, it fell between 10.9% and 12.6%." The same words as the server's. */
export function waysSentence({ others, direction, agree }: Ways, subject: string | null): string {
  const start = `Worked out ${others.length} other ways, ${subject ?? 'it'} ${direction === 'up' ? 'rose' : 'fell'}`
  const sizes = others.map((w) => w.change_pct)
  if (agree === others.length) {
    const [least, most] = [Math.min(...sizes.map(Math.abs)), Math.max(...sizes.map(Math.abs))].map((v) => `${v.toFixed(1)}%`)
    return `${start} ${least === most ? least : `between ${least} and ${most}`}.`
  }
  return `${start} in ${agree || 'none'} of them. The answers run from ${formatChange(Math.min(...sizes))} to ${formatChange(Math.max(...sizes))}.`
}
