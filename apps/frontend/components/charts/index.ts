/**
 * Charts load their drawing code when a chart is on screen, so importing from here is cheap.
 * A page that only needs a table should import './data-table' directly.
 */
export { ChartRenderer, preloadCharts } from './chart-renderer'
export { coversOf } from './covers'
export { DataTable } from './data-table'
export { suggestChart } from './plan'
export type { ChartConfig, ResultData } from './types'
