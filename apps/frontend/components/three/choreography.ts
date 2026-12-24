import { REGIONS, WEEKS, WEST_PRODUCTS, delta, number } from "@/components/landing/story-data"
import { clamp01, ease, lerp, span, type Block } from "./math"

/**
 * Pure staging for the investigation scene: given a stage `s` (0 = hero, 1 to 5 = the steps),
 * where is every block and where is the camera. No three.js in here.
 * Scale: one unit of height is 6,000 in revenue, and every block starts at zero, so heights are honest.
 */
const UNIT = 1 / 6000
export const COL = 0.66
const GAP_X = 1.3
export const GAP_Z = 2.1
/** Weeks stand in rows of this many, the oldest at the back. */
const ROW = 8
const ROWS = Math.ceil(WEEKS.length / ROW)

/** Scroll position in steps -> stage, holding still on each step and moving in between. */
export function stageFromScroll(v: number): number {
  const whole = Math.min(5, Math.floor(v))
  if (whole >= 5) return 5
  const lead = whole === 0 ? 0.08 : 0.24
  return whole + ease((v - whole - lead) / (0.9 - lead))
}

const WEEK_COUNT = WEEKS.length
/**
 * weeks, then the whole latest week, 4 region bodies, 4 region changes, 2 product bodies, 2 product changes,
 * 4 stamps. A change is what went missing, in red, or what a region gained, in grey.
 */
const I_LATEST = WEEK_COUNT - 1
const I_REGION = WEEK_COUNT
const I_REGION_CHANGE = I_REGION + 4
const I_PRODUCT = I_REGION_CHANGE + 4
const I_PRODUCT_CHANGE = I_PRODUCT + 2
export const I_STAMP = I_PRODUCT_CHANGE + 2
export const BLOCK_COUNT = I_STAMP + 4

export const makeBlocks = (): Block[] =>
  Array.from({ length: BLOCK_COUNT }, () => ({ x: 0, y: 0, z: 0, w: COL, h: 0, d: COL, red: 0, fade: 0, cut: 1 }))

const weekX = (i: number) => ((i % ROW) - (ROW - 1)) * GAP_X
const weekZ = (i: number) => (Math.floor(i / ROW) - (ROWS - 1)) * GAP_Z

const regionX = (i: number) => i * 1.15
const productX = (i: number) => i * 1.15
const DRILL_Z = 1.9
export const STAMP_Z = 3.35
export const stampX = (i: number) => -1.2 + i * 1.2
export const RECEIPT = { x: 0.62, z: 0.95, w: 2.5, h: 4.1 }

/** Money a region gained is drawn in grey: it matters less here than what went missing. */
const GAIN_FADE = 0.55

const set = (b: Block, x: number, y: number, z: number, h: number, red: number, fade: number, cut = 1) => {
  // A block that has faded out completely is gone, so it cannot hide what is behind it.
  b.x = x; b.y = y; b.z = z; b.h = fade > 0.995 ? 0 : h; b.red = red; b.fade = fade; b.cut = cut
  b.w = COL; b.d = COL
}

/** How far the caption side of the picture has cleared to bare paper. */
export const veil = (s: number) => span(s, 0.3, 0.85)

/** Writes the state of every block for stage `s`. `intro` runs 0 to 1 once on load. */
export function layout(s: number, intro: number, out: Block[]) {
  // ---- the weeks ----
  const quiet = span(s, 0.1, 0.9)
  const later = span(s, 1.1, 1.8)
  for (let i = 0; i < I_LATEST; i++) {
    const row = Math.floor(i / ROW)
    const grow = ease((intro * 1.9 - (i % ROW) * 0.07 - row * 0.14) / 0.6)
    const isLast = i === I_LATEST - 1
    const fade = isLast ? later * 0.92 : Math.max(quiet * 0.84, later * 0.93)
    set(out[i], weekX(i), 0, weekZ(i), WEEKS[i] * UNIT * grow, 0, fade)
  }

  // ---- the latest week, whole while assembled ----
  // It stands at last week's height for a beat, then the ink drops and leaves red behind.
  const grow = ease((intro * 1.9 - (ROW - 1) * 0.07 - (ROWS - 1) * 0.14) / 0.6)
  const fall = ease((intro - 0.8) / 0.2)
  const before = WEEKS[I_LATEST - 1] * UNIT * grow
  const after = lerp(before, WEEKS[I_LATEST] * UNIT * grow, fall)
  const whole = s < 1.02
  set(out[I_LATEST], 0, 0, 0, whole ? after : 0, 0, 0)

  // ---- split by region: the bricks slide out from under each other, East first ----
  const cut = span(s, 1.0, 1.15)
  const recede = span(s, 2.05, 2.6)
  const vanish = span(s, 3.1, 4.1)
  // Together the regions lost more than the total did, because some gained. The red starts at the
  // size of the total and reaches its full height while the bricks slide out.
  const lost = REGIONS.reduce((sum, r) => sum + Math.max(0, r.before - r.after), 0)
  const swell = lerp((WEEKS[I_LATEST - 1] - WEEKS[I_LATEST]) / lost, 1, span(s, 1.02, 1.4))
  let bodyBase = 0
  let changeBase = WEEKS[I_LATEST] * UNIT
  for (let i = 3; i >= 0; i--) {
    const r = REGIONS[i]
    const gained = r.after > r.before
    const body = Math.min(r.before, r.after) * UNIT
    const change = Math.abs(r.before - r.after) * UNIT * (gained ? 1 : swell)
    const start = 1.12 + (3 - i) * 0.13
    const out1 = span(s, start, start + 0.32)
    const down = span(s, start + 0.12, start + 0.46)
    const x = lerp(0, regionX(i), out1)
    // West itself is opened up in the next step, so it leaves its place to its products.
    const opened = i === 0 && s > 2.18
    const fade = i === 0 ? recede * 0.6 : lerp(recede * 0.9, 1, vanish)
    const y = lerp(bodyBase, 0, down)
    set(out[I_REGION + i], x, y, 0, whole || opened ? 0 : body, 0, fade, cut)
    if (gained) {
      // What it gained is part of this week, so it stays on top of its own brick.
      set(out[I_REGION_CHANGE + i], x, y + body, 0, whole || opened ? 0 : change, 0, Math.max(out1 * GAIN_FADE, fade), cut)
      bodyBase += change
    } else {
      set(out[I_REGION_CHANGE + i], x, lerp(changeBase, body, down), 0, whole || opened ? 0 : change, 1, i === 0 ? 0 : fade, cut)
      changeBase += change
    }
    bodyBase += body
  }
  // While assembled, the first change block stands in for the whole missing amount.
  if (whole) {
    set(out[I_REGION_CHANGE], 0, after, 0, before - after, 1, 0)
  }

  // ---- open West: Trail Pack and everything else step forward ----
  const forward = span(s, 2.3, 2.85)
  const settle = span(s, 2.45, 2.95)
  const split = span(s, 2.18, 2.4)
  const aside = span(s, 3.05, 3.6)
  const [pack, rest] = WEST_PRODUCTS
  const pBody = pack.after * UNIT
  const pLoss = (pack.before - pack.after) * UNIT
  const rBody = rest.after * UNIT
  const rLoss = (rest.before - rest.after) * UNIT
  const westBody = pBody + rBody
  const hidden = s <= 2.18
  const z = lerp(0, DRILL_Z, forward)
  const gap = split * 0.12
  set(out[I_PRODUCT], lerp(0, productX(0), forward), lerp(rBody + gap, 0, settle), z, hidden ? 0 : pBody, 0, 0, split)
  set(out[I_PRODUCT + 1], lerp(0, productX(1), forward), 0, z, hidden ? 0 : rBody, 0, lerp(aside * 0.86, 1, span(s, 4.02, 4.28)), split)
  set(out[I_PRODUCT_CHANGE], lerp(0, productX(0), forward), lerp(westBody + rLoss + gap, pBody, settle), z, hidden ? 0 : pLoss, 1, 0, split)
  set(out[I_PRODUCT_CHANGE + 1], lerp(0, productX(1), forward), lerp(westBody + gap, rBody, settle), z, hidden ? 0 : rLoss, 1, lerp(aside * 0.86, 1, span(s, 4.02, 4.28)), split)

  // ---- the stamp blocks ----
  for (let i = 0; i < 4; i++) {
    const b = out[I_STAMP + i]
    const t = stampTime(s, i)
    const y = t < 0.5 ? lerp(7, 0.02, ease(t * 2)) : lerp(0.02, 7, ease((t - 0.5) * 2))
    b.x = stampX(i); b.z = STAMP_Z; b.y = y
    b.w = 0.98; b.d = 0.62; b.h = t <= 0 || t >= 1 ? 0 : 0.34
    b.red = 0; b.fade = 0; b.cut = 1
  }
}

/** 0 to 1 through one stamp's press. It touches the paper at 0.5. */
export const stampTime = (s: number, i: number) => clamp01((s - (3.4 + i * 0.095)) / 0.29)
export const receiptPrint = (s: number) => span(s, 4.3, 5)
export const stampFade = (s: number) => span(s, 4.05, 4.5)

// ---- camera ------------------------------------------------------------------------------
export interface Shot {
  pos: [number, number, number]
  look: [number, number, number]
  /** Where the subject sits, as a share of the canvas away from its centre (+x right, +y down). */
  shift: [number, number]
}

const WIDE: Shot[] = [
  { pos: [8.5, 21.5, 24.5], look: [-5, 1.2, -3], shift: [0.2, 0.17] },
  { pos: [5.0, 6.4, 16.8], look: [-0.2, 2.6, 0], shift: [0.19, 0.045] },
  { pos: [5.4, 5.2, 14.2], look: [1.75, 1.5, 0], shift: [0.2, 0.05] },
  { pos: [3.1, 3.0, 9.8], look: [0.62, 0.72, 1.9], shift: [0.2, 0.04] },
  { pos: [1.9, 7.6, 12.2], look: [0.6, 0.4, 2.7], shift: [0.21, 0.03] },
  { pos: [1.7, 3.3, 14.2], look: [0.6, 2.0, 1.2], shift: [0.2, 0.02] },
]

/** Phones: the caption is above, so everything sits lower and further away. */
const from = (look: Shot["look"], dir: [number, number, number], distance: number, down: number): Shot => {
  const n = distance / Math.hypot(...dir)
  return { look, pos: [look[0] + dir[0] * n, look[1] + dir[1] * n, look[2] + dir[2] * n], shift: [0, down] }
}
const TALL: Shot[] = [
  from([-4.6, 1.6, -2.4], [0.5, 0.86, 1], 66, 0.305),
  from([-0.4, 2.5, 0], [0.3, 0.22, 1], 33, 0.135),
  from([1.72, 1.1, 0], [0.24, 0.24, 1], 27.5, 0.15),
  from([0.58, 0.6, 1.9], [0.24, 0.24, 1], 15.5, 0.14),
  from([0.6, 0.3, 2.65], [0.08, 0.62, 1], 28, 0.16),
  from([0.62, 1.95, 1.2], [0.03, 0.1, 1], 22.5, 0.13),
]

/** Phones wider than this for their height leave less room under the hero text. story.css uses the same number. */
const SHORT_PHONE = 0.52
const SHORT_BACK = 1.45
export const FOV = 24

export const newShot = (): Shot => ({ pos: [0, 0, 0], look: [0, 0, 0], shift: [0, 0] })
/** Distance haze follows the camera, so the far weeks print lighter in every shot. */
export const hazeFor = ({ pos, look }: Shot): [near: number, far: number] => {
  const reach = Math.hypot(pos[0] - look[0], pos[1] - look[1], pos[2] - look[2])
  return [reach * 1.06, reach * 1.06 + 12]
}

export function shotAt(s: number, tall: boolean, aspect: number, out: Shot): Shot {
  const shots = tall ? TALL : WIDE
  const i = Math.min(4, Math.floor(s))
  const t = clamp01(s - i)
  const a = shots[i]
  const b = shots[i + 1]
  for (let k = 0; k < 3; k++) {
    out.pos[k] = lerp(a.pos[k], b.pos[k], t)
    out.look[k] = lerp(a.look[k], b.look[k], t)
  }
  // Squarer windows (tablets, split screens) step back so nothing leaves the frame.
  const short = tall && aspect > SHORT_PHONE && i === 0 ? 1 - t : 0
  const back = tall ? Math.max(1, 0.46 / aspect) * lerp(1, SHORT_BACK, short) : Math.max(1, 1.5 / aspect) ** 1.12
  for (let k = 0; k < 3; k++) out.pos[k] = out.look[k] + (out.pos[k] - out.look[k]) * back
  out.shift[0] = lerp(a.shift[0], b.shift[0], t)
  out.shift[1] = lerp(a.shift[1], b.shift[1], t) + 0.05 * short
  return out
}

// ---- labels ------------------------------------------------------------------------------
export interface Label {
  text: string
  sub?: string
  red?: boolean
  at: (s: number) => [number, number, number]
  /** Visible window in stage units. */
  from: number
  to: number
}

const top = (p: { before: number; after: number }) => Math.max(p.before, p.after) * UNIT + 0.26
const [LAST_WEEK, THIS_WEEK] = WEEKS.slice(-2)

/** On the hero, over the red: the one thing in the picture that matters. */
export const HERO_LABEL: Label = {
  text: `Revenue down ${number(LAST_WEEK - THIS_WEEK)}`, sub: "in one week", red: true,
  at: () => [COL / 2, LAST_WEEK * UNIT + 0.3, 0], from: -1, to: 0.3,
}

export const LABELS: Label[] = [
  HERO_LABEL,
  { text: number(LAST_WEEK), sub: "last week", at: () => [-GAP_X, 5.1, 0], from: 0.78, to: 1.1 },
  { text: number(THIS_WEEK), sub: "this week", at: () => [0.05, 2.0, COL / 2], from: 0.78, to: 1.1 },
  { text: `\u2212${number(LAST_WEEK - THIS_WEEK)}`, red: true, at: () => [0.95, 4.4, 0], from: 0.78, to: 1.1 },
  ...REGIONS.map(
    (r, i): Label => ({ text: delta(r), sub: r.name, red: i === 0, at: () => [regionX(i), top(r), 0], from: 1.86, to: 2.12 }),
  ),
  ...WEST_PRODUCTS.map(
    (p, i): Label => ({
      text: delta(p), sub: i ? "everything else" : p.name, red: i === 0, at: () => [productX(i), top(p), DRILL_Z], from: 2.86, to: 3.14,
    }),
  ),
]
