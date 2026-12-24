const FAQS = [
  {
    q: "Why not paste the file into ChatGPT?",
    a: "For one question about one file, do that. Use this when the same numbers come back every week. The same checks run each time, each new file is compared with the last one, and the error rate is published.",
  },
  {
    q: "Can it still get something wrong?",
    a: "Yes. It misses small changes, and it sometimes reports one that is only noise. When you type a question, the AI can write the wrong query, for example with the wrong column. That is why you can open the query behind an answer.",
  },
  {
    q: "Does it say why something happened?",
    a: "No. It says where the change sits: which product, region or other group accounts for it, and by how much. The reason is for someone who knows the business. You can write it down next to the finding.",
  },
  {
    q: "What is sent to the AI provider?",
    a: "The names of your columns, their common values and ranges, one sample row, and the results of the queries it runs. Of a private column it gets the name and stand-ins. Your question is sent as you type it. When you check a document, its figures are blanked out first. The text is kept with the results until someone deletes the check. The file is not kept.",
  },
  {
    q: "What can I connect?",
    a: "CSV, Excel and Parquet files, a Postgres or MySQL database, or a web address that returns your data. Claude, Cursor and other MCP clients can ask your datasets questions too, with a key you make in Settings.",
  },
  {
    q: "Can it warn me before a month goes wrong?",
    a: "Set a goal and it shows where the month is heading, as a range. The same method is tried on your own earlier months first, and you are told how far off it was. With too little history it says so.",
  },
]

/** Plain <details>, so it works before any script does. They share a name, so opening one closes the last. */
export function FAQSection() {
  return (
    <section id="faq" data-nav="#faq" className="scroll-mt-16 border-t border-ink py-16 md:py-24">
      <div className="container grid gap-10 md:grid-cols-12">
        <h2 className="heading-display text-[clamp(2.5rem,4.5vw,4rem)] md:col-span-4">
          Fair questions
        </h2>
        <div className="border-t border-ink md:col-span-8">
          {FAQS.map((f, i) => (
            <details key={f.q} name="faq" open={i === 0} className="group/item border-b border-ink/30">
              <summary className="group flex cursor-pointer list-none items-start justify-between gap-6 py-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink [&::-webkit-details-marker]:hidden">
                <h3 className="heading-display text-xl decoration-2 underline-offset-4 group-hover:underline md:text-2xl">{f.q}</h3>
                <span aria-hidden className="relative mt-1 h-4 w-4 shrink-0 before:absolute before:inset-x-0 before:top-1/2 before:h-0.5 before:-translate-y-1/2 before:bg-current after:absolute after:inset-y-0 after:left-1/2 after:w-0.5 after:-translate-x-1/2 after:bg-current after:transition-transform after:duration-200 group-open/item:after:scale-y-0 motion-reduce:after:transition-none" />
              </summary>
              <p className="max-w-[40rem] pb-6 text-base leading-relaxed text-ink md:text-lg md:leading-relaxed">{f.a}</p>
            </details>
          ))}
        </div>
      </div>
    </section>
  )
}
