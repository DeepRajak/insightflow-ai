'use client'

import { useMutation } from '@tanstack/react-query'
import { useRef, useState } from 'react'

import { EvidenceList } from '@/components/investigation/evidence-list'
import { VerdictStamp } from '@/components/investigation/verdict'
import { action } from '@/components/shared/action'
import { WakingNotice, useWakeServer } from '@/components/shared/waking'
import { api, ApiError, type HiddenChange, type Hunt, type HuntOutcome } from '@/lib/api'
import { cn } from '@/lib/utils'

const REGIONS = ['West', 'North', 'South', 'East']
const PRODUCTS = ['Trail Pack', 'Rain Shell', 'Camp Mug', 'Wool Socks']

const OUTCOME: Record<HuntOutcome, { title: string; text: string }> = {
  found: { title: 'Found it', text: 'It named exactly what you hid.' },
  partly: { title: 'Partly right', text: 'It looked in the right place, but did not name exactly what you hid.' },
  doubted: { title: 'It had doubts', text: 'It looked in the right place, then said the change could be noise.' },
  missed: { title: 'You fooled it', text: 'It said nothing stood out.' },
  wrong: { title: 'Wrong place', text: 'It reported a change somewhere else with confidence. This is the worst way to fail.' },
  quiet: { title: 'Right, nothing was there', text: 'It said the week looked normal.' },
  false_alarm: { title: 'False alarm', text: 'You hid nothing, and it still reported a change.' },
}

const place = (h: { region: string | null; product: string | null }) =>
  h.region && h.product ? `${h.product} in the ${h.region}` : h.region ? `everything in the ${h.region}` : h.product ? `${h.product} everywhere` : 'the whole shop'

/** Pick a square of the shop, change its sales last week, and see whether the engine names it. */
export function HideAChange() {
  const asleep = useWakeServer()
  const [spot, setSpot] = useState<{ region: string | null; product: string | null }>({ region: 'West', product: 'Trail Pack' })
  const [size, setSize] = useState(-60)
  const hunt = useMutation({ mutationFn: (body: HiddenChange) => api.accuracy.hide(body) })
  const go = useRef<HTMLButtonElement>(null)
  const done = hunt.data
  const change = size ? (size < 0 ? `cut by ${-size}%` : `raised by ${size}%`) : 'left alone'

  function pick(region: string | null, product: string | null) {
    setSpot({ region, product })
    hunt.reset()
  }
  const inSpot = (region: string, product: string) =>
    size !== 0 && (spot.region === null || spot.region === region) && (spot.product === null || spot.product === product)
  const chosen = (region: string | null, product: string | null) => spot.region === region && spot.product === product
  const named = new Map(done?.result.path.map((p) => [p.dimension, p.segment]))
  const claimed = done && (done.result.verdict === 'solid' || done.result.verdict === 'caution')
  const inNamed = (region: string, product: string) =>
    Boolean(claimed && (named.has('region') || named.has('product'))) &&
    (!named.has('region') || named.get('region') === region) &&
    (!named.has('product') || named.get('product') === product)

  const head = 'w-full px-2 py-3 text-left text-sm font-medium underline decoration-ink/30 underline-offset-4 hover:decoration-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ink sm:text-base'

  return (
    <div className="grid gap-x-14 gap-y-10 lg:grid-cols-12">
      <div className="min-w-0 lg:col-span-7">
        <div className="border border-ink bg-paper-card shadow-[8px_8px_0_#0A0A0A]">
          <table className="w-full table-fixed border-collapse">
            <caption className="sr-only">The shop, by region and product. Press a square, a region or a product to hide a change there.</caption>
            <thead>
              <tr>
                <td className="w-[21%]" />
                {PRODUCTS.map((p) => (
                  <th key={p} scope="col" className="border-l border-ink/20 align-bottom">
                    <button type="button" aria-pressed={chosen(null, p)} onClick={() => pick(null, p)} className={cn(head, chosen(null, p) && 'font-bold decoration-ink decoration-2')}>{p}</button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {REGIONS.map((r) => (
                <tr key={r} className="border-t border-ink/20">
                  <th scope="row">
                    <button type="button" aria-pressed={chosen(r, null)} onClick={() => pick(r, null)} className={cn(head, 'sm:pl-5', chosen(r, null) && 'font-bold decoration-ink decoration-2')}>{r}</button>
                  </th>
                  {PRODUCTS.map((p) => {
                    const hidden = inSpot(r, p)
                    return (
                      <td key={p} className="h-16 border-l border-ink/20 p-0 sm:h-20">
                        <button
                          type="button"
                          onClick={() => pick(r, p)}
                          aria-pressed={chosen(r, p)}
                          aria-label={`${p} in the ${r}${inNamed(r, p) ? ', named by InsightFlow' : ''}`}
                          className="relative block h-full w-full overflow-hidden hover:bg-ink/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-3px] focus-visible:outline-ink"
                        >
                          {/* Height is the share of usual sales left, so a cut leaves a short bar. */}
                          <span aria-hidden className="absolute inset-x-0 bottom-0 bg-ink/15 transition-[height] duration-300" style={{ height: '33%' }} />
                          {hidden && <span aria-hidden className="absolute inset-x-0 bottom-0 bg-ink transition-[height] duration-200" style={{ height: `${(100 + size) / 3}%` }} />}
                          {inNamed(r, p) && <Named />}
                        </button>
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-5 text-sm leading-relaxed text-ink-mute">
          Each square is one product in one region. Grey is a usual week and black is what you leave of it.
          Press a region or a product name to change all of it.
        </p>
      </div>

      <div className="min-w-0 lg:col-span-5">
        <label className="block">
          <span className="text-lg leading-relaxed">
            Last week, <strong>{place(spot)}</strong>: orders <strong className="tabular">{change}</strong>
          </span>
          <input
            type="range"
            min={-90}
            max={200}
            step={5}
            value={size}
            onChange={(e) => {
              setSize(Number(e.target.value))
              hunt.reset()
            }}
            className="mt-5 w-full accent-ink"
          />
        </label>
        <div className="mt-6 flex flex-wrap gap-3">
          <button ref={go} type="button" className={action('primary', 'min-h-12 px-6 text-base')} disabled={hunt.isPending} onClick={() => hunt.mutate({ ...spot, change_pct: size })}>
            {hunt.isPending ? 'Looking…' : 'Hide it and look'}
          </button>
          {size !== 0 && (
            <button type="button" className={action('secondary', 'min-h-12')} disabled={hunt.isPending} onClick={() => { setSize(0); hunt.reset(); go.current?.focus() }}>
              Hide nothing
            </button>
          )}
        </div>

        <div className="mt-8 min-h-[17rem]" aria-live="polite">
          {hunt.isPending ? (
            <div className="border-t border-ink pt-5">
              <p className="heading-display text-4xl text-ink-mute">Looking</p>
              <p className="mt-2 leading-relaxed text-ink-mute">Building a new shop with 32 weeks of orders and investigating it.</p>
              <WakingNotice pending={asleep} after={1500} className="mt-2" />
            </div>
          ) : hunt.error ? (
            <p role="alert" className="border-l-2 border-ink pl-4 leading-relaxed">
              {!(hunt.error instanceof ApiError)
                ? 'That did not work. Try again in a moment.'
                : hunt.error.status === 429 ? 'That is a lot of tries in one minute. Wait a moment and go again.' : hunt.error.message}
            </p>
          ) : done ? <Result key={hunt.submittedAt} hunt={done} /> : (
            <p className="leading-relaxed text-ink-mute">
              It gets a list of orders and nothing else. No AI is used here: the shop, the investigation and the sentence it writes are plain code, run when you press the button.
            </p>
          )}
        </div>
      </div>

      {/* Keeps its line while there is nothing to open, so the page below stays where it is. */}
      <div className="min-h-10 lg:col-span-12">{done && <Receipts key={hunt.submittedAt} hunt={done} />}</div>
    </div>
  )
}

function Named() {
  return (
    <span className="absolute inset-0 m-auto grid h-7 w-[86%] max-w-20 -rotate-6 place-items-center border-2 border-vermillion bg-paper-card text-xs font-semibold text-vermillion-ink duration-300 animate-in fade-in-0 zoom-in-150 motion-reduce:animate-none sm:text-sm">
      Named
    </span>
  )
}

function Result({ hunt }: { hunt: Hunt }) {
  const { title, text } = OUTCOME[hunt.outcome]
  const share = hunt.share_of_sales * 100
  return (
    <div className="border-t border-ink pt-5">
      <p className="heading-display text-4xl">{title}</p>
      <p className="mt-2 leading-relaxed">
        {text}
        {hunt.hidden.change_pct !== 0 && ` You moved ${share < 1 ? 'less than 1' : `about ${share.toFixed(0)}`}% of the shop's usual sales.`}
      </p>
      <p className="mt-5 text-sm text-ink-mute">It wrote</p>
      <p className="mt-1 text-lg font-semibold leading-snug">{hunt.result.story.headline}</p>
      <div className="mt-3"><VerdictStamp verdict={hunt.result.verdict} /></div>
    </div>
  )
}

function Receipts({ hunt }: { hunt: Hunt }) {
  const [open, setOpen] = useState<Set<string>>(new Set())
  const { evidence, checks } = hunt.result
  return (
    <details>
      <summary className="cursor-pointer py-2 font-medium underline decoration-ink/30 underline-offset-4 hover:decoration-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink">
        See its {checks.length} checks and {evidence.length} queries
      </summary>
      <ul className="mt-5 grid gap-x-10 gap-y-5 md:grid-cols-2">
        {checks.map((c) => (
          <li key={c.id}>
            <p className="font-semibold">{c.title}</p>
            <p className="mt-1 leading-relaxed text-ink-mute">{c.detail}</p>
          </li>
        ))}
      </ul>
      <div className="mt-8">
        <EvidenceList
          items={evidence}
          open={open}
          onToggle={(id, on) => setOpen((was) => {
            if (was.has(id) === on) return was
            const next = new Set(was)
            if (on) next.add(id)
            else next.delete(id)
            return next
          })}
        />
      </div>
    </details>
  )
}
