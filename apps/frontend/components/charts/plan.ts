/**
 * Decides how a result is drawn, before any chart library is loaded. The AI only suggests a form:
 * a pie of twelve slices becomes bars, a line through unordered names becomes bars, and rows a
 * chart would hide are shown as a table instead.
 */
import { coloursFor } from './colours'
import { columnName, dateValue, fullNumber, isCode, isCodeName, isPercent, labelsFor, type Labels } from './shared-styles'
import { EDITORIAL_PALETTE, INK, REST, type ChartConfig, type Covers, type ResultData } from './types'

export type Form =
  | 'line' | 'area' | 'columns' | 'histogram' | 'scatter' // drawn by recharts
  | 'bars' | 'pie' | 'heatmap' | 'box' | 'figures' | 'table' // plain HTML and SVG

export interface Series {
  key: string
  label: string
  colour: string
}

/** One place on the axis. `x` is milliseconds for a date, and each series has its own key. */
export interface Row {
  x: string | number
  [key: string]: string | number | null
}

export interface Plan {
  form: Form
  /** Column names, for number formats and words. */
  x: string
  y: string
  heading: string
  /** The chart in words, for people who cannot see it. */
  summary: string
  /** What the reader must know about what is not drawn. */
  note: string | null
  data: Row[]
  series: Series[]
  labels: Labels
  dated: boolean
  /** Places whose month, week or year the data covers only in part. They are drawn dashed, so they do not read as a fall. */
  partial: Array<Row['x']>
}

/** Row heights of the bars drawn for names. */
export const BAR = { row: 34, thin: 24, between: 12 }

/** The height one name takes, with all its series and the space under them. */
export const barHeight = ({ series }: Plan) => (series.length > 1 ? series.length * BAR.thin + BAR.between : BAR.row)

/** How many names fit in this height. The table always has all of them. */
export const barsThatFit = (plan: Plan, height: number) =>
  Math.max(plan.series.length > 1 ? 2 : 5, Math.floor(height / barHeight(plan)))

/** The same for the rows of a box chart, which are 40px tall under a line of 18px. */
export const boxesThatFit = (height: number) => Math.max(5, Math.floor((height - 30) / 40))

const TABLE: Plan = {
  form: 'table', x: '', y: '', heading: '', summary: '', note: null, data: [], series: [], labels: labelsFor([]), dated: false, partial: [],
}
const DRAWN = ['line', 'area', 'bar', 'pie', 'scatter', 'histogram', 'heatmap', 'box']
const HOUR = 3_600_000
const DAY = 24 * HOUR
const CALLED: Partial<Record<Form, string>> = { line: 'Line', area: 'Area', columns: 'Column', histogram: 'Column' }

/** Names that have an order of their own: 2026-Q1, Week 12, March, Monday. */
const STEP =
  /^(\d{4}[- ]?[qhw]\d{1,2}|q[1-4]\b.*|(w|week) ?\d{1,2}\b.*|(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|oct(ober)?|nov(ember)?|dec(ember)?)\.?( \d{2,4})?|(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)(day|sday|nesday|rsday|urday)?)$/i

const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
const WEEKDAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']

/** Where such a name comes in its order. Weekdays are below zero, to tell them from months. */
function stepOf(name: string): number {
  const word = name.slice(0, 3).toLowerCase()
  const numbers = (name.match(/\d+/g) ?? []).map(Number)
  if (MONTHS.includes(word)) return (numbers[0] ?? 0) * 12 + MONTHS.indexOf(word)
  if (WEEKDAYS.includes(word)) return WEEKDAYS.indexOf(word) - 7
  return (numbers.find((n) => n > 99) ?? 0) * 100 + (numbers.find((n) => n <= 99) ?? 0)
}

/** November, December, January is in order too: the year, or the week, turned in between. */
function flows(steps: number[]): boolean {
  const turn = steps.findIndex((s, i) => i > 0 && s < steps[i - 1])
  if (turn < 0) return true
  const [last, first] = [steps[turn - 1], steps[turn]]
  if (!(last === 11 && first === 0) && !(last === -1 && first === -7)) return false
  return steps.slice(turn).every((s, i, rest) => s < steps[0] && (!i || s >= rest[i - 1]))
}

/** Names with an order of their own, put in it. SQL often returns them by size, or April before January. */
function arrange<T>(items: T[], name: (item: T) => string): T[] {
  const names = items.map((item) => name(item).trim())
  if (!names.every((n) => STEP.test(n))) return items
  const steps = names.map(stepOf)
  if (flows(steps)) return items
  if (flows([...steps].reverse())) return [...items].reverse()
  return items.map((item, i) => ({ item, step: steps[i] })).sort((a, b) => a.step - b.step).map((s) => s.item)
}

/** A slice of an average is not a part of anything. */
const NOT_A_PART = /(^|[^a-z])(avg|average|mean|median|rate|ratio|min|max|per|change|growth|price|rating|score|age)([^a-z]|$)/i

/** Whole numbers that count time, so a missing one is a hole and not just a number nobody has. */
const COUNTS_TIME = /(^|_)(year|quarter|month|week|day|hour)s?(_|$)/i

const sameWay = (v: number[]) => v.every((n, i) => !i || n > v[i - 1]) || v.every((n, i) => !i || n < v[i - 1])
/** For the middle of a sentence. SKU and SUM(x) stay as they are. */
const uncapitalise = (text: string) => (/^[A-Z][a-z]/.test(text) ? text[0].toLowerCase() + text.slice(1) : text)
const list = (names: string[]) => (names.length < 2 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`)

export function planChart(kind: string, config: ChartConfig, { columns, rows }: ResultData, view = '', covers: Covers = null): Plan {
  if (rows.length === 1 && columns.length <= 4) return { ...TABLE, form: 'figures' }
  if (!DRAWN.includes(kind) || rows.length < 2) return TABLE

  const values = (column: string) => { const i = columns.indexOf(column); return rows.map((r) => r[i]) }
  const numeric = columns.filter((c) => {
    const present = values(c).filter((v) => v != null)
    return present.length > 0 && present.every((v) => typeof v === 'number')
  })
  const known = (c: string | undefined) => (c && columns.includes(c) ? c : undefined)
  const count = (column: string) => new Set(values(column).map(String)).size
  const allDates = (column: string) => {
    const present = values(column).filter((v) => v != null)
    return present.length > 0 && present.every((v) => dateValue(v) != null)
  }

  let x = known(config.x_column) ?? columns.find((c) => !numeric.includes(c)) ?? columns[0]
  const wantedY = known(config.y_column)
  const y = wantedY && wantedY !== x && numeric.includes(wantedY)
    ? wantedY
    : numeric.find((c) => c !== x && !isCodeName(c)) ?? numeric.find((c) => c !== x)

  // Counts per day are not counts per range. They are drawn as dates, below.
  if (kind === 'histogram' && !(allDates(x) && count(x) === rows.length)) return histogram(x, y)
  if (!y) return TABLE

  if (kind === 'scatter') {
    const plan = scatter(x, y)
    if (plan) return plan
  }
  if (kind === 'heatmap') {
    const plan = heatmap(x)
    if (plan) return plan
  }
  if (kind === 'box' && rows.length > count(x)) {
    const grouped = !numeric.includes(x) || isCode(x, values(x))
    const figures = values(y)
    const names = grouped ? new Set(values(x).filter((_, i) => figures[i] != null).map((v) => String(v ?? 'Blank'))) : ['']
    return {
      ...TABLE, form: 'box', x: grouped ? x : '', y, data: [...names].map((name) => ({ x: name })),
      heading: `Spread of ${lower(y)}${grouped ? ` by ${lower(x)}` : ''}`,
    }
  }

  // One series per value of this column, so "revenue by month and region" is not one line that zigzags.
  let by = known(config.color_column)
  if (by === x || by === y) by = undefined
  if (!by && count(x) < rows.length) {
    const spare = columns.filter((c) => c !== x && c !== y && (!numeric.includes(c) || isCodeName(c)))
    if (spare.length === 1) by = spare[0]
  }
  if (by && count(x) === rows.length) by = undefined // one row per place, so the colour would only repeat the axis
  if (by && count(x) === 1) { x = by; by = undefined }

  const line = kind === 'line' || kind === 'area'
  const present = values(x).filter((v) => v != null)
  const dated = allDates(x)
  const places = [...new Set(present)]
  const steps = !dated && !numeric.includes(x) && present.length === rows.length && places.every((v) => STEP.test(String(v).trim()))
    ? places.map((v) => stepOf(String(v).trim()))
    : null
  // Bars that came sorted by size keep that order. A line never may: it says that one follows the other.
  const ordered = dated || (numeric.includes(x)
    ? line || sameWay(places as number[])
    : steps !== null && (line || flows(steps) || flows([...steps].reverse())))

  const split = divide(x, y, by, EDITORIAL_PALETTE.length, dated)
  if (split.clash) {
    return { ...TABLE, note: `Several rows share the same ${lower(x)}${by ? ` and ${lower(by)}` : ''}, so a chart would hide some of them.` }
  }
  const { left, blank } = split
  const name = by ? labelsFor(split.series.map((s) => s.label)).full : String
  const series = split.series.map((s) => ({ ...s, label: name(s.label) }))
  const { data, broken } = inOrder(split.data, series)
  // Filled areas hide each other, and a bar thinner than a few pixels says less than a line.
  const form: Form = line
    ? (kind === 'area' && series.length === 1 ? 'area' : 'line')
    : data.length * series.length > 60 ? 'line' : 'columns'
  const undrawn = numeric.filter((c) => c !== x && c !== y && c !== by && !isCodeName(c)).map(columnName)
  const cut = ordered ? cutShort(data, x, dated, covers) : null
  const notes = [
    cut?.words,
    left > 0 && by && `The ${series.length} largest of ${series.length + left} are drawn. The table has the rest.`,
    blank > 0 && `${blank === 1 ? 'One row has' : `${blank} rows have`} no ${lower(x)}, so ${blank === 1 ? 'it is' : 'they are'} only in the table.`,
    broken && `Dates with no rows are left out${form === 'columns' ? '' : ', so the line runs straight across them'}.`,
    undrawn.length > 0 && `${undrawn.length > 3 ? `${undrawn.length} other figures` : list(undrawn)} ${undrawn.length === 1 ? 'is' : 'are'} only in the table.`,
  ].filter(Boolean)
  const shown = {
    x, y, data, series, dated, partial: cut?.places ?? [],
    heading: `${columnName(y)} by ${lower(x)}${by ? ` and ${lower(by)}` : ''}`,
    note: notes.join(' ') || null,
    labels: labelsFor(values(x).filter((v) => !dated || v != null)),
    summary: '',
  }

  // The rows may be the top five of many, which only the query knows.
  if (kind === 'pie' && !by && isWhole()) {
    return { ...shown, form: 'pie', series: slices(data), note: [`Shares of these ${data.length} together.`, ...notes].join(' ') }
  }
  return ordered ? described({ ...shown, form }) : { ...shown, form: 'bars' }

  // ── The parts ───────────────────────────────────────────────────

  function lower(column: string) {
    return uncapitalise(columnName(column))
  }

  /** Dates, numbers and names of months from first to last, with the holes between them. */
  function inOrder(data: Row[], series: Series[]): { data: Row[]; broken: boolean } {
    if (dated) return fillGaps(data, series)
    if (!ordered) return { data, broken: false }
    if (!numeric.includes(x)) return { data: arrange(data, (r) => String(r.x)), broken: false }
    data.sort((a, b) => (a.x as number) - (b.x as number))
    return COUNTS_TIME.test(x) ? { data: fillGaps(data, series, true).data, broken: false } : { data, broken: false }
  }

  function divide(x: string, y: string, by: string | undefined, limit: number, dated: boolean) {
    const xs = values(x), ys = values(y), names = by ? values(by) : []
    const size = new Map<string, number>()
    const at = new Map<string, Map<string, number | null>>()
    const place = new Map<string, string | number>()
    let clash = false
    let blank = 0
    rows.forEach((_, i) => {
      if (dated && xs[i] == null) { blank += 1; return }
      const key = String(xs[i])
      const name = by ? String(names[i] ?? 'Blank') : y
      const value = ys[i] as number | null
      size.set(name, (size.get(name) ?? 0) + Math.abs(value ?? 0))
      const cells = at.get(key) ?? new Map<string, number | null>()
      clash ||= cells.has(name)
      at.set(key, cells.set(name, value ?? null))
      place.set(key, dated ? (dateValue(xs[i]) as number) : typeof xs[i] === 'number' ? (xs[i] as number) : String(xs[i] ?? 'Blank'))
    })
    const drawn = [...size].sort((a, b) => b[1] - a[1]).map(([name]) => name).slice(0, limit)
    const colours = !by ? [INK] : drawn.length <= EDITORIAL_PALETTE.length && Number.isFinite(limit) ? coloursFor(view, drawn) : []
    const series: Series[] = drawn.map((name, i) => ({ key: `s${i}`, label: by ? name : columnName(y), colour: colours[i] ?? REST }))
    const data: Row[] = [...at].map(([key, cells]) => {
      const row: Row = { x: place.get(key) as string | number }
      // No row for this pair means no figure, which is not the same as zero.
      drawn.forEach((name, i) => { row[`s${i}`] = cells.get(name) ?? null })
      return row
    })
    if (dated) data.sort((a, b) => (a.x as number) - (b.x as number))
    return { data, series, left: size.size - drawn.length, clash, blank }
  }

  /** Few parts, all above zero, that add up to something. */
  function isWhole() {
    const parts = values(y as string) as Array<number | null>
    const total = parts.reduce<number>((sum, v) => sum + (v ?? 0), 0)
    return parts.length <= EDITORIAL_PALETTE.length && !dated && !NOT_A_PART.test(y as string) &&
      parts.every((v) => v != null && v > 0) && (!isPercent(y as string) || Math.abs(total - 100) < 1.5)
  }

  /** Each slice gets a colour, largest first. */
  function slices(data: Row[]): Series[] {
    const sorted = [...data].sort((a, b) => (b.s0 as number) - (a.s0 as number))
    const colours = coloursFor(view, sorted.map((r) => String(r.x)))
    return sorted.map((r, i) => ({ key: String(r.x), label: String(r.x), colour: colours[i] }))
  }

  function scatter(x: string, y: string): Plan | null {
    const xs = values(x), ys = values(y)
    const dated = xs.some((v) => v != null) && xs.every((v) => v == null || dateValue(v) != null)
    if (!dated && !numeric.includes(x)) return null
    const color = known(config.color_column)
    const by = color && color !== x && color !== y && count(color) > 1 && count(color) <= 24 ? color : undefined
    const title = columns.find((c) => c !== by && c !== x && !numeric.includes(c) && count(c) === rows.length)
    const groups = by ? values(by).map((v) => String(v ?? 'Blank')) : []
    const names = title ? values(title) : []
    const often = [...new Set(groups)].sort((a, b) => groups.filter((g) => g === b).length - groups.filter((g) => g === a).length)
    // Four shapes can be told apart at this size. The rest share one.
    const own = often.length <= 4 ? often : often.slice(0, 3)
    const colours = coloursFor(view, own)
    const series: Series[] = by
      ? own.map((name, i) => ({ key: name, label: name, colour: colours[i] }))
      : [{ key: '', label: columnName(y), colour: INK }]
    if (often.length > own.length) series.push({ key: '\u0000rest', label: `${often.length - own.length} others`, colour: REST })
    const data: Row[] = []
    rows.forEach((_, i) => {
      const at = dated ? dateValue(xs[i]) : (xs[i] as number | null)
      if (at == null || ys[i] == null) return
      const group = by ? (own.includes(groups[i]) ? groups[i] : '\u0000rest') : ''
      data.push({ x: at, s0: ys[i] as number, group, name: title ? String(names[i] ?? '') : by ? groups[i] : '' })
    })
    if (data.length < 2) return null
    const missing = rows.length - data.length
    return {
      form: 'scatter', x, y, data, series, dated, partial: [], labels: labelsFor(dated ? xs.filter((v) => v != null) : []),
      heading: `${columnName(y)} against ${lower(x)}`,
      note: missing ? `${missing} ${missing === 1 ? 'row is' : 'rows are'} missing one of the two figures and not drawn.` : null,
      summary: `Scatter chart of ${lower(y)} against ${lower(x)}, ${data.length} points${by ? `, grouped by ${lower(by)}` : ''}.`,
    }
  }

  function heatmap(x: string): Plan | null {
    // The other side of the grid is a name, or failing that the column with the fewest values.
    const side = columns.filter((c) => c !== x)
      .sort((a, b) => Number(numeric.includes(a)) - Number(numeric.includes(b)) || count(a) - count(b))[0]
    const value = numeric.filter((c) => c !== x && c !== side).pop()
    if (!side || !value) return null
    const xs = values(x)
    const dated = xs.every((v) => dateValue(v) != null)
    const { data, series, clash } = divide(x, value, side, Infinity, dated)
    if (clash || data.length > 40 || series.length > 40) return null
    if (numeric.includes(x)) data.sort((a, b) => (a.x as number) - (b.x as number))
    const first = [...new Set(values(side).map((v) => String(v ?? 'Blank')))]
    const sides = numeric.includes(side) || first.every((v) => dateValue(v) != null)
      ? first.sort((a, b) => a.localeCompare(b, 'en', { numeric: true }))
      : arrange(first, String)
    series.sort((a, b) => sides.indexOf(a.label) - sides.indexOf(b.label))
    return {
      form: 'heatmap', x, y: value, data: dated || numeric.includes(x) ? data : arrange(data, (r) => String(r.x)),
      series, dated, partial: [], labels: labelsFor(xs), summary: '', note: null,
      heading: `${columnName(value)} by ${lower(x)} and ${lower(side)}`,
    }
  }

  function histogram(x: string, y: string | undefined): Plan {
    const counted = y && count(x) === rows.length && rows.length <= 60 && values(y).every((v) => Number.isInteger(v) && (v as number) >= 0)
    const plan = { ...TABLE, form: 'histogram' as const, x, y: y ?? '' }
    if (counted && y) {
      const xs = values(x), ys = values(y) as number[]
      let data: Row[] = xs.map((v, i) => ({ x: typeof v === 'number' ? v : String(v ?? 'Blank'), s0: ys[i] }))
      let labels = labelsFor([])
      if (numeric.includes(x) && xs.every((v) => v != null)) {
        data.sort((a, b) => (a.x as number) - (b.x as number))
        const starts = data.map((r) => r.x as number)
        const step = Math.min(...starts.slice(1).map((v, i) => v - starts[i]))
        const slots = Math.round((starts[starts.length - 1] - starts[0]) / step) + 1
        // SQL returns no row for an empty range. Left out, the gap would not be seen.
        if (slots > data.length && slots <= 80) {
          const have = new Map(data.map((r) => [Math.round(((r.x as number) - starts[0]) / step), r]))
          data = Array.from({ length: slots }, (_, i) => have.get(i) ?? { x: +(starts[0] + i * step).toPrecision(12), s0: 0 })
        }
        labels = ranges(step, x)
      }
      return described({ ...plan, data, labels, series: [{ key: 's0', label: columnName(y), colour: INK }], heading: `${columnName(y)} by ${lower(x)}` })
    }
    const column = numeric.includes(x) ? x : y
    if (!column) return TABLE
    const numbers = (values(column) as Array<number | null>).filter((v): v is number => v != null)
    const { step, data } = bins(numbers)
    if (data.length < 2) return TABLE
    const left = rows.length - numbers.length
    return described({
      ...plan, x: column, y: 'rows', data, labels: ranges(step, column), series: [{ key: 's0', label: 'Rows', colour: INK }],
      heading: `How many rows fall in each range of ${lower(column)}`,
      note: left ? `${left} blank ${left === 1 ? 'value is' : 'values are'} left out.` : null,
    })
  }

  function ranges(step: number, column: string): Labels {
    const write = isCode(column, values(column)) ? String : (v: number) => fullNumber(+v.toPrecision(12), column)
    return {
      short: (v) => write(v as number),
      full: (v) => (step === 1 && Number.isInteger(v) ? write(v as number) : `${write(v as number)} to ${write((v as number) + step)}`),
    }
  }

  function described(plan: Plan): Plan {
    const { data, series, labels, y } = plan
    let text = `${CALLED[plan.form]} chart: ${uncapitalise(plan.heading)}`
    if (series.length > 1) text += `, for ${list(series.map((s) => s.label))}`
    text += plan.form === 'histogram' ? '.' : `, from ${labels.full(data[0].x)} to ${labels.full(data[data.length - 1].x)}.`
    if (series.length === 1) {
      const points = data.filter((r) => r.s0 != null && !plan.partial.includes(r.x)).sort((a, b) => (b.s0 as number) - (a.s0 as number))
      const [high, low] = [points[0], points[points.length - 1]]
      if (points.length > 1) text += ` Highest ${fullNumber(high.s0, y)} (${labels.full(high.x)}), lowest ${fullNumber(low.s0, y)} (${labels.full(low.x)}).`
    }
    return { ...plan, summary: text }
  }
}

const monthOf = (ms: number) => { const d = new Date(ms); return d.getUTCFullYear() * 12 + d.getUTCMonth() }
const startOf = (month: number) => Date.UTC(Math.floor(month / 12), month % 12, 1)
const gcd = (a: number, b: number): number => (b ? gcd(b, a % b) : a)
const gapsOf = (at: number[]) => at.slice(1).map((v, i) => v - at[i])

/** The step all these places are on: in months when each is the first of one, in milliseconds otherwise. */
function pace(at: number[]): { monthly: boolean; step: number } {
  const monthly = at.every((ms) => ms % DAY === 0 && new Date(ms).getUTCDate() === 1)
  return { monthly, step: gapsOf(monthly ? at.map(monthOf) : at).reduce(gcd, 0) }
}

/**
 * Put back hours, days, weeks, months or years that have no row, so a hole in the data shows as a hole.
 * `counted` is for plain numbers. `broken` says that there were too many to put back.
 */
function fillGaps(data: Row[], series: Series[], counted = false): { data: Row[]; broken: boolean } {
  const at = data.map((r) => r.x as number)
  if (at.length < 3 || !at.every(Number.isInteger)) return { data, broken: false }
  const { monthly, step } = counted ? { monthly: false, step: gapsOf(at).reduce(gcd, 0) } : pace(at)
  if (!counted && !monthly && step < HOUR) return { data, broken: false }
  const last = at[at.length - 1]
  let all: number[] = []
  // Seven: even a shop that opens one day a week is followed to the end.
  for (let v = at[0]; v <= last && all.length <= at.length * 7; v = monthly ? startOf(monthOf(v) + step) : v + step) all.push(v)
  const whole = all[all.length - 1] === last
  // A day of the week that never comes up is a day the shop is closed, not a hole.
  if (!counted && step === DAY && last - at[0] >= 7 * DAY) {
    const open = new Set(at.map((ms) => new Date(ms).getUTCDay()))
    all = all.filter((ms) => open.has(new Date(ms).getUTCDay()))
  }
  if (all.length === at.length) return { data, broken: false }
  if (!whole || all.length > at.length * 2) return { data, broken: true }
  const have = new Map(data.map((r) => [r.x, r]))
  return { data: all.map((v) => have.get(v) ?? { x: v, ...Object.fromEntries(series.map((s) => [s.key, null])) }), broken: false }
}

/**
 * Periods the data starts or stops in the middle of. Half a month beside a whole one looks like a crash.
 * The same rule as `is_part` in the API's periods.py, which leaves them out of its comparisons.
 */
function cutShort(data: Row[], x: string, dated: boolean, covers: Covers): { places: Array<Row['x']>; words: string } | null {
  const [first, last] = (covers ?? [null, null]).map((day) => dateValue(day?.slice(0, 10)))
  if ((first == null && last == null) || data.length < 2 || !(dated || (/year/i.test(x) && typeof data[0].x === 'number'))) return null
  const at = data.map((r) => (dated ? (r.x as number) : Date.UTC(r.x as number, 0, 1)))
  const { monthly, step } = pace(at)
  const sure = (word: RegExp) => at.length > 2 || word.test(x)
  const grain = monthly
    ? step % 12 === 0 && sure(/year/i) ? 'year' : step % 3 === 0 && sure(/quarter/i) ? 'quarter' : 'month'
    : step >= 7 * DAY && step % (7 * DAY) === 0 && sure(/week/i) ? 'week' : null
  if (!grain) return null
  const end = (start: number) =>
    grain === 'week' ? start + 7 * DAY : startOf(monthOf(start) + { month: 1, quarter: 3, year: 12 }[grain])
  const spare = (grain === 'week' ? 1 : 3) * DAY // shops close on Sundays and holidays
  // One row a month, dated the first: the data is made of months, so none of them is cut.
  if (last != null && at.includes(last) && (first == null || at.includes(first))) return null
  const cut = at.flatMap((start, i) => {
    const late = first != null && start + spare < first && first < end(start)
    const early = last != null && start <= last && last < end(start) - DAY - spare
    return late || early ? [i] : []
  })
  if (!cut.length) return null

  const one = cut.length === 1
  const write = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-GB', { ...options, timeZone: 'UTC' })
  const year = new Date(at[0]).getUTCFullYear() !== new Date(at[at.length - 1]).getUTCFullYear() ? 'numeric' as const : undefined
  const format = grain === 'year' ? write({ year: 'numeric' }) : grain === 'week' ? write({ day: 'numeric', month: 'short', year }) : write({ month: 'long', year })
  const names = list(cut.map((i) => format.format(at[i])))
  return {
    places: cut.map((i) => data[i].x),
    words: grain === 'month' || grain === 'year'
      ? `${names} ${one ? `is not a whole ${grain}` : `are not whole ${grain}s`}.`
      : `The ${grain}${one ? '' : 's'} ${grain === 'week' ? 'of' : 'from'} ${names} ${one ? 'is' : 'are'} not whole.`,
  }
}

/** Round ranges that cover the values, about as many as the square root of how many there are. */
function bins(values: number[]): { step: number; data: Row[] } {
  if (!values.length) return { step: 1, data: [] }
  const low = Math.min(...values)
  const high = Math.max(...values)
  const rough = (high - low) / Math.min(20, Math.max(5, Math.ceil(Math.sqrt(values.length)))) || 1
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = Math.max(values.every(Number.isInteger) ? 1 : 0, ([1, 2, 5, 10].find((m) => m * power >= rough) ?? 10) * power)
  const start = Math.floor(low / step)
  const counts = new Array<number>(Math.floor(high / step) - start + 1).fill(0)
  for (const v of values) counts[Math.min(counts.length - 1, Math.max(0, Math.floor(v / step) - start))] += 1
  return { step, data: counts.map((n, i) => ({ x: +((start + i) * step).toPrecision(12), s0: n })) }
}

/** A chart for a result nobody chose one for, such as SQL typed by hand. Null when a table says it better. */
export function suggestChart(result: ResultData): { kind: string; config: ChartConfig } | null {
  const { columns, rows } = result
  if (rows.length < 2) return null
  const values = (i: number) => rows.map((r) => r[i]).filter((v) => v != null)
  const kinds = columns.map((_, i) => {
    const v = values(i)
    if (!v.length) return 'empty'
    return v.every((n) => typeof n === 'number') ? 'number' : v.every((d) => dateValue(d) != null) ? 'date' : 'name'
  })
  const pick = (kind: (typeof kinds)[number]) => kinds.indexOf(kind)
  const x = [pick('date'), pick('name'), pick('number')].find((i) => i >= 0) ?? -1
  // An id is a name made of digits. Bars of ids would say nothing.
  const y = kinds.findIndex((k, i) => k === 'number' && i !== x && !isCodeName(columns[i]))
  if (x < 0 || y < 0) return null
  const once = new Set(rows.map((r) => String(r[x]))).size === rows.length
  const kind = kinds[x] === 'date' ? 'line' : kinds[x] === 'name' || (once && rows.length <= 40) ? 'bar' : 'scatter'
  const config: ChartConfig = { x_column: columns[x], y_column: columns[y] }
  return planChart(kind, config, result).form === 'table' ? null : { kind, config }
}
