import { plainName, splitsOf } from '@/components/datasets/facts'
import { action } from '@/components/shared/action'
import type { DatasetDetail } from '@/lib/api'
import { quoted } from './column-list'

/** First queries made from this dataset's own definitions, for someone who does not want to start from nothing. */
function starts(dataset: DatasetDetail): Array<{ name: string; sql: string }> {
  const measure = dataset.metrics.find((m) => m.kind === 'measure')
  const [split] = splitsOf(dataset)
  const day = dataset.metrics.find((m) => m.kind === 'dimension' && m.data_type === 'time')
  const [what, as] = measure ? [measure.expression, quoted(measure.name)] : ['count(*)', 'rows_found']
  const title = measure ? plainName(measure.name) : 'Rows'
  return [
    split && {
      name: `${title} for each ${plainName(split.name).toLowerCase()}`,
      sql: `SELECT ${split.expression} AS ${quoted(split.name)}, ${what} AS ${as}\nFROM data\nGROUP BY 1\nORDER BY 2 DESC`,
    },
    day && {
      name: `${title} for each month`,
      sql: `SELECT date_trunc('month', ${day.expression}) AS month, ${what} AS ${as}\nFROM data\nGROUP BY 1\nORDER BY 1`,
    },
    { name: 'How many rows there are', sql: 'SELECT count(*) AS rows_found\nFROM data' },
  ].filter((s) => typeof s === 'object')
}

export function StartFrom({ dataset, onPick }: { dataset: DatasetDetail; onPick: (sql: string) => void }) {
  return (
    <section aria-labelledby="start-from">
      <h2 id="start-from" className="heading-display text-2xl">Or start from one of these</h2>
      <p className="mt-1 text-ink-mute">Each uses this dataset&apos;s own definitions. The result shows here.</p>
      <ul className="mt-4 flex flex-wrap gap-2">
        {starts(dataset).map((s) => (
          <li key={s.name}>
            <button type="button" onClick={() => onPick(s.sql)} className={action('small', 'text-left')}>{s.name}</button>
          </li>
        ))}
      </ul>
    </section>
  )
}
