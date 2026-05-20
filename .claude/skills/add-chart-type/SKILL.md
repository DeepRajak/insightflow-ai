---
name: add-chart-type
description: Use when adding a new visualization to InsightFlow's frontend — bar, line, pie, scatter, heatmap, histogram, area, box, treemap, sankey, or any other chart type that needs to be selectable by the AI service or pinned to a dashboard. Encodes the ChartRenderer switch pattern, Recharts vs Plotly decision tree, dynamic-import for heavy libs, and the chart_config schema contract with the backend.
---

# Add a chart type to InsightFlow

The frontend has ONE central component, `components/charts/ChartRenderer.tsx`, that all chat answers and dashboard widgets go through. Adding a chart type = adding a case to its switch, plus a child component.

## 1. The chart_config contract (backend → frontend)

The AI service emits this JSON in every NL→SQL response (see `app/services/ai/prompts.py`):

```json
{
  "chart_type": "bar | line | pie | scatter | heatmap | histogram | area | box | table",
  "chart_config": {
    "x_column": "region",
    "y_column": "revenue",
    "title": "Revenue by Region",
    "color_column": "category",       // optional
    "aggregate": "sum"                 // optional: sum | avg | count | max | min
  },
  "result_data": {
    "columns": ["region", "revenue"],
    "rows": [["North", 12500], ["South", 9800], ...]
  }
}
```

When you add a chart type, you're adding a new value to `chart_type` AND a new shape (often) to `chart_config`.

## 2. Plan first

```
CHART TYPE: [treemap — example]
WHEN AI PICKS IT: [hierarchical data with sum aggregation]
LIBRARY: [Recharts | Plotly] — decision tree below
chart_config FIELDS: [path_columns: string[], value_column: string, ...]
PRD CONSTRAINT: [is this in the PRD's "8 chart types"? if not, add to docs]
```

### Recharts vs Plotly decision tree

| Use **Recharts** when | Use **Plotly** when |
|---|---|
| Standard 2D chart (bar/line/pie/scatter/area/histogram) | Statistical (box, violin, heatmap) |
| Bundle size matters | 3D, sankey, treemap, choropleth |
| You want consistent styling with the rest of the app | You need scientific-grade controls |
| Sub-100KB add | OK with 500KB+ (must dynamic-import) |

Recharts is in the main bundle. Plotly **must** be dynamic-imported.

## 3. File order

### Step A — Update the AI prompt to know about the new type

`apps/backend/app/services/ai/prompts.py` — the `NL_TO_SQL_SYSTEM` prompt explicitly enumerates supported chart_types. Add yours:

```python
"chart_type": "bar|line|pie|scatter|heatmap|histogram|area|box|table|treemap"  # added treemap
```

Update the structured-output schema if you have one (`response_schema` enum).

### Step B — Add child component in `components/charts/`

**Recharts pattern (bundled):**

```tsx
// components/charts/AreaChart.tsx
'use client'
import {
  AreaChart as RechartsArea, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid,
} from 'recharts'

interface Props {
  data: Record<string, unknown>[]
  config: { x_column: string; y_column: string; title: string; color_column?: string }
  height?: number
}

export function AreaChart({ data, config, height = 300 }: Props) {
  if (!data || data.length === 0) {
    return (
      <div className="flex h-32 items-center justify-center text-sm text-muted-foreground">
        No data to display
      </div>
    )
  }
  return (
    <div>
      {config.title && (
        <h3 className="mb-2 font-serif text-lg italic">{config.title}</h3>
      )}
      <ResponsiveContainer width="100%" height={height}>
        <RechartsArea data={data} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(0,0,0,0.06)" />
          <XAxis dataKey={config.x_column} stroke="currentColor" fontSize={11} />
          <YAxis stroke="currentColor" fontSize={11} />
          <Tooltip
            contentStyle={{
              background: '#FAF7F2', border: '1px solid #0a0a0a',
              fontFamily: 'IBM Plex Mono, monospace', fontSize: 11,
            }}
          />
          <Area type="monotone" dataKey={config.y_column} stroke="#D2391E" fill="#D2391E33" />
        </RechartsArea>
      </ResponsiveContainer>
    </div>
  )
}
```

**Plotly pattern (dynamic-imported to keep out of initial bundle):**

```tsx
// components/charts/HeatmapChart.tsx
'use client'
import dynamic from 'next/dynamic'

// Plotly is ~600KB — dynamic import + no SSR
const Plot = dynamic(() => import('react-plotly.js'), { ssr: false, loading: () => <div className="h-64" /> })

interface Props {
  data: Record<string, unknown>[]
  config: { x_column: string; y_column: string; value_column: string; title?: string }
  height?: number
}

export function HeatmapChart({ data, config, height = 400 }: Props) {
  if (!data || data.length === 0) return <EmptyState />

  // Pivot rows to matrix
  const xVals = [...new Set(data.map(d => d[config.x_column]))]
  const yVals = [...new Set(data.map(d => d[config.y_column]))]
  const z = yVals.map(y =>
    xVals.map(x => {
      const cell = data.find(d => d[config.x_column] === x && d[config.y_column] === y)
      return cell ? Number(cell[config.value_column]) : null
    })
  )

  return (
    <Plot
      data={[{ type: 'heatmap', x: xVals, y: yVals, z, colorscale: [[0, '#FAF7F2'], [1, '#D2391E']] }]}
      layout={{
        title: config.title, height, margin: { t: 40, l: 80, r: 20, b: 60 },
        paper_bgcolor: 'transparent', plot_bgcolor: 'transparent',
        font: { family: 'Hanken Grotesk, sans-serif', size: 11 },
      }}
      config={{ displayModeBar: false, responsive: true }}
      style={{ width: '100%' }}
    />
  )
}
```

### Step C — Add to the switch in `ChartRenderer.tsx`

```tsx
// components/charts/ChartRenderer.tsx
import { BarChart } from './BarChart'
import { LineChart } from './LineChart'
import { AreaChart } from './AreaChart'             // NEW
import { HeatmapChart } from './HeatmapChart'

interface ChartRendererProps {
  chartType: 'bar' | 'line' | 'pie' | 'scatter' | 'heatmap' | 'histogram' | 'area' | 'box' | 'table'
  chartConfig: Record<string, unknown>
  data: Record<string, unknown>[]
  height?: number
}

export function ChartRenderer({ chartType, chartConfig, data, height }: ChartRendererProps) {
  const props = { config: chartConfig, data, height }
  switch (chartType) {
    case 'bar':       return <BarChart {...props as any} />
    case 'line':      return <LineChart {...props as any} />
    case 'area':      return <AreaChart {...props as any} />           // NEW
    case 'heatmap':   return <HeatmapChart {...props as any} />
    // ...
    case 'table':     return <DataTable rows={data} />
    default:
      return <div className="text-sm text-muted-foreground">Unsupported chart: {chartType}</div>
  }
}
```

### Step D — Add to backend chart_type union (if Pydantic-validated)

If `app/schemas/query.py` has a `Literal[...]` enum for chart_type, extend it:

```python
ChartType = Literal["bar", "line", "pie", "scatter", "heatmap", "histogram", "area", "box", "table", "treemap"]
```

### Step E — Test in the chat page

1. Restart frontend
2. Ask a question that should produce the new chart type (e.g. "show a heatmap of orders by month and region")
3. Check that the AI picks the new `chart_type` value
4. Check that ChartRenderer renders it correctly
5. Try empty data + missing columns to confirm graceful handling

## 4. Common gotchas

- **`'use client'` directive is required** for every chart component (they use browser-only libs like ResizeObserver under the hood)
- **Don't statically import Plotly** — initial bundle balloons by 600KB
- **Recharts ResponsiveContainer requires a parent with defined height** or it renders 0px tall. Always set `height` on the wrapper.
- **Color tokens:** use `#D2391E` (vermillion) for primary data and `#0a0a0a` (ink) for axes/grid — matches the editorial palette
- **Tooltip styling matters:** default Recharts tooltip clashes with the editorial aesthetic. Override `contentStyle` to paper bg + ink border + mono font.
- **AI may emit unknown chart_types** (Gemini Flash sometimes hallucinates). The `default` case in the switch must render gracefully, not throw.

## 5. CHECK

```
□ Backend prompt template lists the new chart_type
□ Backend schema (if any) includes the new chart_type in its Literal union
□ Child component in components/charts/ handles empty data + missing config fields
□ Component uses 'use client' directive
□ Plotly-based components use dynamic import + ssr: false
□ Switch case added to ChartRenderer
□ Colors use the editorial palette (vermillion + ink, paper bg)
□ Tooltip styled to match editorial aesthetic (paper bg, mono font)
□ Tested in /datasets/[id]/chat — AI picks the type → renders correctly
□ Empty-data state tested — shows "No data" not a crash
□ Bundle impact checked: next build → ensure new Plotly chart didn't end up in main bundle
□ Mobile: chart resizes correctly at 375px viewport
```
