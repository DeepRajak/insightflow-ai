---
name: add-chart-type
description: Use when adding a new visualization to InsightFlow's frontend (treemap, sankey, funnel or any other form that the AI, the SQL page or a dashboard should be able to draw), or when changing how an existing form is chosen or drawn. Covers planChart in plan.ts, the drawing components, ChartRenderer's lazy loading, and the chart_config contract with the backend.
---

# Add a chart type to InsightFlow

Every result in the app is drawn by `components/charts/chart-renderer.tsx`: answers in Ask, the SQL page and dashboards.
It works in two steps, and most of the work is in the first:

1. **`plan.ts` decides.** `planChart(kind, config, result, view)` looks at the rows and returns a `Plan`: the form that
   suits them, the points, the series, the heading, a summary in words and a note on what is left out. The kind that was
   asked for is a wish. Rows no chart can show honestly come out as a table.
2. **One component draws the plan.** Only the code for that form is downloaded.

The library for axes is Recharts. Everything else is plain HTML and SVG. There is no Plotly. Do not add a chart library.

## 1. What the backend sends

```
chart_type:   bar | line | area | pie | scatter | histogram | heatmap | table
chart_config: { chart_type, x_column, y_column, title, color_column? }
result_data:  { columns: string[], rows: unknown[][] }
```

- The list is `CHART_TYPES` in `app/services/ai/prompts.py`. The frontend can also draw `box`, which the AI is not offered.
- `_chart_config` in `app/services/ai/service.py` keeps a column only when it is in the result, and drops every other field.
  There is no `aggregate`: SQL has already done the arithmetic.

## 2. Decide first

```
KIND:           [the word in chart_type]
SHAPE OF ROWS:  [what the result must look like for this form to be right]
OTHERWISE:      [which existing form, or a table]
WHAT IT SAYS:   [the one thing a reader sees here that a bar chart does not show]
DRAWN WITH:     [Recharts, only if it has axes | HTML or SVG]
FIELDS:         [does it need more than x, y and colour? try hard to avoid it]
```

## 3. Files, in order

**A. Backend.** Add the kind to `CHART_TYPES`, and say in `PLAN_SYSTEM` when to pick it (the line that starts
"Time series: line."). If the form needs a new field, add it to the schema there and let `_chart_config` pass it.

**B. `plan.ts`.**
- Add the kind to `DRAWN`, and the form to `Form`. They are not the same list: the kind `bar` becomes the form `columns`
  on a time axis and `bars` for names.
- Add a branch in `planChart` that checks the rows and returns a `Plan`. Fall back when they do not fit.
- Fill `summary`. It is what a screen reader says. Forms drawn on axes get theirs at the end through `CALLED`.
- Use `note` for anything the picture leaves out, such as negative values in a pie.
- `labelsFor` gives the names on the axis, `coloursFor(view, names)` the colours.
- If a typed SQL query should get this form by itself, add it to `suggestChart`.

**C. The drawing**, a new kebab-case file with a default export. It receives `{ plan, result, width, height }`. Take only
what you need.

```tsx
// components/charts/funnel-chart.tsx
import type { Plan } from './plan'
import { fullNumber } from './shared-styles'

/** Steps in order, each as wide as its share of the first. */
export default function FunnelChart({ plan }: { plan: Plan }) {
  const first = Number(plan.data[0].s0) || 1
  return (
    <ol aria-label={plan.summary}>
      {plan.data.map((row) => (
        <li key={String(row.x)} className="flex items-center gap-3 py-1 text-sm">
          <span className="w-40 truncate">{plan.labels.full(row.x)}</span>
          <span className="h-5 bg-ink" style={{ width: `${(Number(row.s0) / first) * 50}%` }} />
          <span className="tabular">{fullNumber(row.s0, plan.y)}</span>
        </li>
      ))}
    </ol>
  )
}
```

With Recharts, start from `line-chart.tsx` and take `grid`, `xAxis(plan)`, `yAxis(plan)`, `zeroLine(plan)` and
`tooltip(plan)` from `cartesian.tsx`. Set `isAnimationActive={false}`.

**D. `chart-renderer.tsx`.** Add the file to `LOAD` and `DRAW`. If it has axes, add it to `ON_AXES`: it then gets a fixed
height, `role="img"` and the summary as its label. If not, give its height to `roughHeight`, so nothing below jumps when
it arrives, and put the summary on it yourself.

The title, the legend, the note and the switch to a table come from `ChartShell`. Do not draw them again.

## 4. Rules

- One series is `INK`. Several take `EDITORIAL_PALETTE` in order, and `REST` for "everything else". Red only marks what
  changed. See `docs/DESIGN.md`, 2.4 and 10.
- Bars start at zero. A missing value is a gap, never a zero.
- Numbers: `fullNumber(value, column)` in words and tooltips, `tickNumbers(values, column)` on axes.
- Import a table from `./data-table`, not from the `index.ts` of the folder, which brings the renderer with it.
- Recharts reads a prop set to `undefined` as "no default". Leave the prop out instead.
- An unknown kind must end as a table, never as an error.

## 5. Check

```
[ ] CHART_TYPES and the prompt name it, and _chart_config lets its fields through
[ ] planChart falls back for one row, empty rows, no numbers, negative numbers and more than 20 names
[ ] summary and note are right for this form
[ ] It loads through LOAD, so no page downloads it before it is needed
[ ] It reads well at 375px, in print and with a keyboard
[ ] The switch to a table shows the same figures
[ ] npm run typecheck and npm run lint are clean in apps/frontend
[ ] tests/test_services/test_answers.py still passes, with a case for the new kind
```
