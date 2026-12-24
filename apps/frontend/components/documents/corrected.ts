import type { CheckedFigure } from '@/lib/api'

import { inUnit } from './status'

/** "Over 500" and "nearly 500" stay false with the exact figure in them, and so does "500 or more". */
const BOUND_BEFORE = /\b(?:over|under|above|below|than|at least|at most|nearly|almost|exceed(?:s|ed|ing)?|topped)\s+(?:an?\s+|the\s+)?$/i
const BOUND_AFTER = /^\s?(?:\+|or (?:more|less|fewer|above|below|over|under|higher|lower)\b)/i
/** Points are not percent, and a figure from the data does not say which of the two it is. */
const POINTS = /(?:pp|points?)$/i

/**
 * What to write instead of a wrong figure. Null when putting a number in would not make the sentence
 * true: "fell 12%" about something that rose. `letters` is the whole text.
 */
export function replacement(letters: string[], f: CheckedFigure): string | null {
  const { value, is_change } = f.readings[0]
  const before = letters.slice(Math.max(0, f.start - 24), f.start).join('')
  const after = letters.slice(f.end, f.end + 12).join('')
  // A minus sign, or a range such as 10-20, is not part of the figure and would stay in front of it.
  const direction = is_change ? f.said && Math.sign(value) === f.said : value >= 0 && !/[-−–]$/.test(before)
  if (f.wrong_way || !direction || BOUND_BEFORE.test(before) || BOUND_AFTER.test(after) || POINTS.test(f.text)) return null
  return inUnit(f, Math.abs(value)) // the word beside it already says which way
}

/** The text with each wrong figure replaced by the one from the data, and the ones that need new words. */
export function correctedText(text: string, figures: CheckedFigure[]) {
  const letters = Array.from(text) // the server counts whole characters
  let out = ''
  let at = 0
  let changed = 0
  const left: CheckedFigure[] = []
  for (const f of [...figures].sort((a, b) => a.start - b.start)) {
    if (f.status !== 'mismatch') continue
    const instead = replacement(letters, f)
    if (instead == null) {
      left.push(f)
      continue
    }
    out += letters.slice(at, f.start).join('') + instead
    at = f.end
    changed += 1
  }
  return { text: out + letters.slice(at).join(''), changed, left }
}
