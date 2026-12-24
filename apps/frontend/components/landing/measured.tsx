import results from "@/lib/accuracy.json"
import { Parallax, Reveal } from "@/components/motion"
import { bigChanges } from "@/components/accuracy/summary"
import { ActionLink } from "./action-link"

/** Measured results. In every row a fuller bar is better, and what is missing from it is what went wrong. */
export function MeasuredSection() {
  const { engine, questions, documents } = results
  const big = bigChanges()
  const { quiet } = engine
  const rows = [
    {
      good: big.found,
      of: big.tried,
      title: "large hidden changes named exactly",
      text: "Large is at least 5% of the shop's sales. Smaller ones are missed more often.",
    },
    {
      good: quiet.tried - quiet.false_alarm,
      of: quiet.tried,
      title: "quiet shops with no false alarm",
      text: `Nothing was hidden in these. The other ${quiet.false_alarm} got a false alarm.`,
    },
    {
      good: questions.answerable.right + questions.unanswerable.right,
      of: questions.answerable.tried + questions.unanswerable.tried,
      title: "typed questions handled correctly",
      text: "The query result was right, or it said the data holds no answer. The sentence around it was not scored.",
    },
    {
      good: documents.wrong.mismatch,
      of: documents.wrong.tried,
      title: "wrong figures caught in test reports",
      text: `It also confirmed ${documents.right.match} of ${documents.right.tried} right ones. The sentences were clear, with one figure each.`,
    },
  ]
  return (
    <section id="measured" className="overflow-x-clip border-t border-ink bg-ink py-16 text-paper md:py-24">
      <div className="container grid grid-cols-1 gap-x-14 gap-y-10 lg:grid-cols-12">
        <Parallax offset={50} className="lg:col-span-5">
          <h2 className="heading-display text-[clamp(2.5rem,5.5vw,5rem)]">How often it is right</h2>
          <p className="mt-5 max-w-[30rem] text-lg leading-relaxed md:mt-7">
            Changes were hidden in made-up shops, and InsightFlow had to say what happened. The misses are published with
            the hits. You can hide a change yourself, without an account.
          </p>
          <ActionLink href="/accuracy" tone="paper" className="mt-7">Hide a change and test it</ActionLink>
        </Parallax>
        <dl className="lg:col-span-7">
          {rows.map((r, i) => (
            <div key={r.title} className="border-t border-paper/40 py-5 last:pb-0">
              <dt className="flex flex-wrap items-baseline gap-x-4">
                <span className="heading-display tabular text-4xl md:text-5xl">{r.good} of {r.of}</span>
                <span className="text-lg font-semibold">{r.title}</span>
              </dt>
              <dd className="mt-3">
                <Reveal variant="wipe" delay={i * 0.06} duration={0.9} className="border border-paper/60 p-0.5">
                  <div aria-hidden className="h-2 bg-paper" style={{ width: `${(r.good / r.of) * 100}%` }} />
                </Reveal>
                <p className="mt-2.5 leading-relaxed text-paper/85">{r.text}</p>
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  )
}
