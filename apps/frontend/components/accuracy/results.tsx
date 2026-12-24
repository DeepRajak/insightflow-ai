import type { ReactNode } from 'react'

import { bigChanges, type Outcomes } from '@/components/accuracy/summary'
import { VERDICT } from '@/components/investigation/verdict'
import { Reveal } from '@/components/motion'
import results from '@/lib/accuracy.json'
import { REPO_URL } from '@/lib/site'
import { cn } from '@/lib/utils'

const PARTS = [
  { key: 'found', label: 'Named exactly', fill: 'bg-ink' },
  { key: 'partly', label: 'Partly right', fill: 'bg-ink-mute' },
  { key: 'doubted', label: 'Right place, called possible noise', fill: 'bg-[#A89F8C]' },
  { key: 'missed', label: 'Said nothing stood out', fill: 'border border-ink/50 bg-paper-card' },
  { key: 'wrong', label: 'Confidently wrong', fill: 'bg-vermillion' },
] as const

interface Stamped {
  stamp: 'solid' | 'caution'
  exact: number
  partly: number
  wrong_place: number
  false_alarm: number
}
/** How the findings did, by the stamp they got. Missing until the measurement has written it. */
const { by_stamp, engine: { by_stamp: within } } = results as { by_stamp?: Stamped[]; engine: { all: unknown; by_stamp?: Stamped[] } }
const STAMPS = by_stamp ?? within

const pct = (v: number) => `${Math.round(v * 100)}%`
const range = (from: number, to: number) =>
  from === 0 ? `Under ${pct(to)} of sales` : to === 1 ? `${pct(from)} of sales or more` : `${pct(from)} to ${pct(to)} of sales`

export function Results() {
  const { engine, questions, documents } = results
  const big = bigChanges()
  const day = new Date(`${questions.measured_on ?? results.measured_on}T00:00:00Z`).toLocaleDateString('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric' })
  const { quiet } = engine
  const small = engine.by_weight.filter((b) => b.to <= 0.05).reverse()
  const asked = questions.answerable.tried + questions.unanswerable.tried
  const right = questions.answerable.right + questions.unanswerable.right
  return (
    <div className="space-y-16 md:space-y-24">
      <Block
        title={`It named ${big.found} of ${big.tried} changes worth 5% of sales or more`}
        text={`If a shop sells 1,000 a week, 5% is a change of 50. That limit is a choice, and below it the score is lower: ${small.map((b) => `${b.found} of ${b.tried} ${b.from ? `between ${pct(b.from)} and ${pct(b.to)}` : `under ${pct(b.to)}`}`).join(', and ')}. In all, ${engine.all.tried} made-up shops each had one change hidden in a region, a product or both. It came in six sizes: sales cut by 20, 40, 60 or 80%, or raised by 40 or 80%.`}
      >
        <ul className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
          {PARTS.map((p) => (
            <li key={p.key} className="flex items-center gap-2"><span aria-hidden className={cn('h-3.5 w-3.5', p.fill)} />{p.label}</li>
          ))}
        </ul>
        <div className="mt-8 space-y-7">
          {[...engine.by_weight].reverse().map((b) => (
            <div key={b.from}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 text-sm sm:text-base">
                <h3 className="font-semibold">{range(b.from, b.to)}</h3>
                <p className="tabular text-ink-mute">{b.found} of {b.tried} named exactly</p>
              </div>
              <Reveal variant="wipe" duration={0.9} className="mt-2"><Bar row={b} /></Reveal>
              <p className="tabular mt-2 text-sm text-ink-mute">{theRest(b)}</p>
            </div>
          ))}
        </div>
        <details className="mt-8">
          <summary className="w-fit cursor-pointer py-2.5 text-sm text-ink-mute hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">Show as a table</summary>
          <div className="overflow-x-auto">
            <table className="tabular mt-4 w-full min-w-[42rem] text-sm">
              <thead>
                <tr className="border-b border-ink text-left text-ink-mute">
                  <th scope="col" className="py-2 pr-4 font-medium">Size of the change</th>
                  {PARTS.map((p) => <th key={p.key} scope="col" className="py-2 pr-4 font-medium">{p.label}</th>)}
                  <th scope="col" className="py-2 font-medium">Shops</th>
                </tr>
              </thead>
              <tbody>
                {engine.by_weight.map((b) => (
                  <tr key={b.from} className="border-b border-ink/10">
                    <th scope="row" className="py-2 pr-4 text-left font-normal">{range(b.from, b.to)}</th>
                    {PARTS.map((p) => <td key={p.key} className="py-2 pr-4">{b[p.key]}</td>)}
                    <td className="py-2">{b.tried}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      </Block>

      <Block
        title={`It raised a false alarm in ${quiet.false_alarm} of ${quiet.tried} quiet shops`}
        text={`Another ${quiet.tried} shops had nothing hidden in them. In about 1 in ${Math.round(quiet.tried / quiet.false_alarm)}, the red squares, it reported a change when there was only ordinary week-to-week movement.`}
      >
        <Reveal variant="fade">
          <div role="img" aria-label={`${quiet.tried} squares, ${quiet.false_alarm} of them red`} className="grid grid-cols-[repeat(24,minmax(0,1fr))] gap-[3px] sm:grid-cols-[repeat(40,minmax(0,1fr))]">
            {Array.from({ length: quiet.tried }, (_, i) => (
              <span key={i} className={cn('aspect-square', i < quiet.false_alarm ? 'bg-vermillion' : 'bg-ink/20')} />
            ))}
          </div>
        </Reveal>
      </Block>

      {STAMPS && <Stamps rows={STAMPS} />}

      <Block
        title={`It handled ${right} of ${asked} questions correctly`}
        text={`${asked} plain-language questions and their correct queries were written down before any was asked. The score is for the result of the query. The sentence written around it was not scored. ${questions.unanswerable.tried} of the questions cannot be answered from the data, such as the profit margin when no cost is recorded. It should say so, and did ${questions.unanswerable.right === questions.unanswerable.tried ? 'every time' : `${questions.unanswerable.right} times`}.`}
      >
        <p className="font-semibold">Counted as wrong</p>
        <ul className="mt-3 border-t border-ink">
          {questions.misses.map((m) => <li key={m.question} className="border-b border-ink/20 py-3.5 text-lg">{m.question}</li>)}
        </ul>
        {questions.misses.every((m) => m.gave_table) && (
          <p className="mt-4 leading-relaxed text-ink-mute">Each time it gave a short table instead of the one figure that was asked for.</p>
        )}
      </Block>

      <Block
        title={`It caught ${documents.wrong.mismatch} of ${documents.wrong.tried} wrong figures in a report`}
        text={`${documents.sentences} sentences were checked against two made-up shops each, once with the right figure and once with a wrong one. The wrong ones were 6% to 35% off, or said a number rose when it fell.`}
      >
        <dl className="grid gap-px border border-ink bg-ink sm:grid-cols-2">
          <Cell value={`${documents.right.match} of ${documents.right.tried}`} text="right figures confirmed" />
          <Cell value={`${documents.wrong.mismatch} of ${documents.wrong.tried}`} text="wrong figures caught" />
        </dl>
        <p className="mt-5 leading-relaxed text-ink-mute">
          These were clear sentences with one figure each. Real reports are vaguer, so expect it to do worse on them.
        </p>
      </Block>

      <section className="grid gap-x-14 gap-y-6 border-t border-ink pt-10 lg:grid-cols-12">
        <h2 className="heading-display text-4xl lg:col-span-5">What this does not prove</h2>
        <div className="space-y-4 text-lg leading-relaxed lg:col-span-7">
          <p>
            Every test used one kind of made-up shop, because the truth has to be known to keep score. Your data will be
            messier. One person made both the tool and the test, AI agents did the reviewing, and {asked} questions is a
            small set.
          </p>
          <p>
            The shops in the first two tests were not used while building the engine. Those results need no AI and come
            out the same every time. The other two used {questions.model} on {day} and can vary a little.
          </p>
          <p>
            The report sentences helped to find and fix a mistake in the checker before this run on new shops, so that
            score is the kindest of the four.
          </p>
          <p>
            To repeat the first two tests, run <code className="break-words bg-ink px-2 py-1 font-mono text-sm text-paper">python scripts/measure_accuracy.py engine 0</code>
            {' '}and then the same with <code className="bg-ink px-2 py-1 font-mono text-sm text-paper">engine 1</code>.
            {REPO_URL && (
              <>
                {' '}
                <a href={REPO_URL} className="font-medium underline decoration-ink/40 underline-offset-4 hover:decoration-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink">Read the code</a>
              </>
            )}
          </p>
        </div>
      </section>
    </div>
  )
}

/** What the stamp on a finding was worth in the same test. */
function Stamps({ rows }: { rows: Stamped[] }) {
  const count = (r: Stamped) => r.exact + r.partly + r.wrong_place + r.false_alarm
  const solid = rows.find((r) => r.stamp === 'solid')
  const caution = rows.find((r) => r.stamp === 'caution')
  if (!solid || !count(solid)) return null
  const passed = VERDICT.solid.label
  const no = caution && count(caution) > 0 && caution.exact / count(caution) >= solid.exact / count(solid)
  return (
    <Block
      title={`Of ${count(solid)} findings stamped \u201c${passed}\u201d, ${solid.exact} were exactly right`}
      text={`The stamp says that the checks came back clean, and a finding can still be wrong: ${solid.wrong_place} named the wrong place and ${solid.false_alarm} were false alarms.${no ? ` The ones stamped \u201c${VERDICT.caution.label}\u201d did no worse, so the stamp alone does not tell a right finding from a wrong one.` : ''}`}
    >
      <div className="overflow-x-auto focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink" tabIndex={0} role="region" aria-label="Findings by stamp">
        <table className="tabular w-full text-left">
          <thead>
            <tr className="border-b border-ink align-bottom text-sm text-ink-mute">
              {['Stamp', 'Exactly right', 'Partly right', 'Wrong place', 'False alarm', 'All'].map((h, i) => (
                <th key={h} scope="col" className={cn('py-2.5 pr-3 font-medium', i && 'text-right last:pr-0')}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.stamp} className="border-b border-ink/20">
                <th scope="row" className="py-3.5 pr-3 font-semibold">{VERDICT[r.stamp].label}</th>
                {[r.exact, r.partly, r.wrong_place, r.false_alarm, count(r)].map((n, i) => (
                  <td key={i} className="py-3.5 pr-3 text-right text-lg last:pr-0 md:text-xl">{n}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Block>
  )
}

/** The misses in words, so the bar is not the only place they show. */
function theRest(row: Outcomes) {
  const said = [
    [row.missed, 'said nothing stood out'],
    [row.doubted, 'called it possible noise'],
    [row.partly, 'partly right'],
    [row.wrong, 'confidently wrong'],
  ] as const
  return `The rest: ${said.filter(([n]) => n).map(([n, what]) => `${n} ${what}`).join(', ')}.`
}

function Block({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <section className="grid gap-x-14 gap-y-8 border-t border-ink pt-10 lg:grid-cols-12">
      <div className="lg:col-span-5">
        <div className="lg:sticky lg:top-28">
          <h2 className="heading-display text-4xl md:text-5xl">{title}</h2>
          <p className="mt-5 max-w-[34rem] text-lg leading-relaxed">{text}</p>
        </div>
      </div>
      <div className="min-w-0 lg:col-span-7">{children}</div>
    </section>
  )
}

function Bar({ row }: { row: Outcomes }) {
  return (
    <div className="flex h-9 gap-0.5" aria-hidden>
      {PARTS.filter((p) => row[p.key]).map((p) => (
        <span key={p.key} title={`${p.label}: ${row[p.key]}`} className={cn('h-full min-w-[3px]', p.fill)} style={{ flexGrow: row[p.key], flexBasis: 0 }} />
      ))}
    </div>
  )
}

function Cell({ value, text }: { value: string; text: string }) {
  return (
    <div className="flex flex-col-reverse bg-paper-card p-6">
      <dt className="mt-1">{text}</dt>
      <dd className="heading-display tabular text-5xl">{value}</dd>
    </div>
  )
}
