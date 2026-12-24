import { EDITORIAL_PALETTE } from './types'

const views = new Map<string, Map<string, number>>()

/**
 * Colours for these names. Within one page a name keeps the colour it was first given, so West is
 * the same green in every chart. Colours no other name on the page has are handed out first.
 */
export function coloursFor(view: string, names: string[]): string[] {
  const known = views.get(view) ?? new Map<string, number>()
  views.set(view, known)
  const used = new Set<number>()
  const picked = names.map((name) => {
    const at = known.get(name)
    if (at === undefined || used.has(at)) return null
    used.add(at)
    return at
  })
  const taken = new Set(known.values())
  const free = EDITORIAL_PALETTE.map((_, i) => i)
    .filter((i) => !used.has(i))
    .sort((a, b) => Number(taken.has(a)) - Number(taken.has(b)) || a - b)
  return names.map((name, i) => {
    const at = picked[i] ?? free.shift() ?? 0
    if (!known.has(name)) known.set(name, at)
    return EDITORIAL_PALETTE[at]
  })
}
