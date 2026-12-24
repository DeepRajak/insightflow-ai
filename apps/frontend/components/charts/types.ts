/**
 * What the server sends for a chart (app/services/ai/service.py, _chart_config), and the site's chart colours.
 */

export interface ChartConfig {
  x_column?: string
  y_column?: string
  color_column?: string     // splits the chart into one series per value
  title?: string
}

export interface ResultData {
  columns: string[]
  rows: unknown[][]
}

/** First and last day of the data behind a result, as "2026-05-11". Null where it is not known. */
export type Covers = readonly [first: string | null, last: string | null] | null

/**
 * Colours that tell categories apart, in this order. Every pair was checked for colour-blind readers.
 * Red is left out on purpose: here it always means "this is what changed".
 */
export const EDITORIAL_PALETTE = [
  '#1A7F50', // green
  '#BD8000', // ochre
  '#2F6DB0', // blue
  '#94407F', // plum
  '#00A3B4', // teal
] as const

/** Everything that has no colour of its own. */
export const REST = '#8A8375'
export const INK = '#0A0A0A'
export const INK_MUTE = '#605A4D'
export const CARD = '#FFFEFB'
