/**
 * The one investigation told across the landing page: the made-up outdoor shop everyone gets as
 * the sample, and the write-up at /example. The figures are that run's, rounded only when shown, so the
 * page and the write-up agree (lib/example-investigation.json). The shop has no currency, so neither do these.
 */
export interface Part {
  name: string
  before: number
  after: number
}

/** Revenue per week, oldest first. The last two weeks are the ones in the story. */
export const WEEKS = [
  29496, 29702, 28804, 28497, 28986, 28289, 28604, 28487, 28891, 30099, 29637, 29806, 28806, 29735, 28083, 30081,
  28721, 30493, 29197, 29742, 28331, 29292, 29600, 27708, 29423, 28219, 30014, 28822, 28748, 28801, 28896.6, 25268.3,
]
export const BEFORE = WEEKS[WEEKS.length - 2]
export const AFTER = WEEKS[WEEKS.length - 1]

export const REGIONS: Part[] = [
  { name: "West", before: 10047.4, after: 5890.9 },
  { name: "North", before: 7663.8, after: 7521.3 },
  { name: "South", before: 6102.9, after: 6756.3 },
  { name: "East", before: 5082.5, after: 5099.8 },
]

export const WEST_PRODUCTS: Part[] = [
  { name: "Trail Pack", before: 4398.9, after: 490.2 },
  { name: "Everything else", before: 5648.5, after: 5400.7 },
]

/** Four of the checks, as the reader sees them and as they are stamped. */
export const CHECKS = [
  { stamp: ["7 of 7", "days"], label: "Is the week finished?", result: "Yes, all 7 days are in" },
  { stamp: ["Outside", "normal"], label: "Is this normal movement?", result: "Unlikely, 29,025 was expected" },
  { stamp: ["No single", "order"], label: "Is it one large order?", result: "No, still down 3,370 without it" },
  { stamp: ["Nothing", "missing"], label: "Is any data missing?", result: "No sign of it" },
]
/** How many of all the checks came back clean, as the receipt prints it. The sample is too short for the eighth. */
export const CHECKS_PASSED = "7 of 8"

export const number = (n: number) => Math.abs(n).toLocaleString("en-US", { maximumFractionDigits: 0 })
/** A change with its sign, "\u22124,157" or "+653". */
export const delta = (p: Part) => `${p.after < p.before ? "\u2212" : "+"}${number(p.after - p.before)}`

export const RECEIPT_SQL = `SELECT date_trunc('week', order_date)
  AS week, SUM(revenue) AS revenue
FROM data
WHERE region = 'West'
  AND product = 'Trail Pack'
  AND order_date >= DATE '2026-12-07'
  AND order_date < DATE '2026-12-21'
GROUP BY week
ORDER BY week`

/** What the printed receipt lists, on the drawing and in the 3D scene. */
export const RECEIPT_ROWS: Array<[label: string, value: string, red?: boolean]> = [
  ["Week of 7 Dec", number(WEST_PRODUCTS[0].before)],
  ["Week of 14 Dec", number(WEST_PRODUCTS[0].after)],
  ["Change", delta(WEST_PRODUCTS[0]), true],
  ["Share of West's drop", "94%"],
]

export interface Step {
  id: string
  name: string
  title: string
  /** One paragraph for each stage of the scene, in the order they are shown. */
  parts: string[]
  /** The stages of the 3D scene this step plays (components/three/choreography.ts). */
  stages: number[]
}

const [WEST, , SOUTH] = REGIONS
const [PACK] = WEST_PRODUCTS

export const STEPS: Step[] = [
  {
    id: "notice",
    name: "Notice",
    title: "Revenue fell 12.6% in a week.",
    parts: [`It went from ${number(BEFORE)} to ${number(AFTER)}. The weeks before it show what is normal for this shop, and this one is well outside that.`],
    stages: [1],
  },
  {
    id: "locate",
    name: "Locate",
    title: "It sits in one product, in one region.",
    parts: [
      `West lost ${number(WEST.after - WEST.before)}. That is more than the whole drop, because South gained ${number(SOUTH.after - SOUTH.before)}.`,
      `Inside West, Trail Pack went from ${number(PACK.before)} to ${number(PACK.after)}. That accounts for 94% of what West lost.`,
    ],
    stages: [2, 3],
  },
  {
    id: "challenge",
    name: "Challenge",
    title: "Can it be proved wrong?",
    parts: ["A doubt in any of the main checks lowers the grade of the finding, and the write-up says which one."],
    stages: [4],
  },
  {
    id: "receipt",
    name: "Receipt",
    title: "Then it prints the receipt.",
    parts: ["The finding comes with the query behind it. Whoever asks where the number came from can read the answer."],
    stages: [5],
  },
]
