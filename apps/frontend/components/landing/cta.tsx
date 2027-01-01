import { OpenDemo } from "@/components/shared/open-demo"
import { REPO_URL } from "@/lib/site"
import { ActionLink, actionLink } from "./action-link"
import { Byline } from "./byline"
import { PrintedReceipt } from "./printed-receipt"

/** The end of the page: what to do, what it costs, who made it and where the code is. */
export function CTASection() {
  return (
    <section className="relative overflow-clip border-t border-ink bg-vermillion-ink text-paper">
      <div className="container grid gap-x-12 gap-y-10 pt-16 md:grid-cols-12 md:pt-24">
        <div className="min-w-0 md:col-span-7 md:pb-24">
          <h2 className="heading-display text-[clamp(2.9rem,6.6vw,6.25rem)]">Bring a file and a question.</h2>
          <p className="mt-5 max-w-[30rem] text-lg leading-relaxed md:mt-7">
            Upload a spreadsheet, ask what changed, and read the query behind the answer. It is free. There is no card to
            enter, and the demo needs no account.
          </p>
          <div className="mt-7 flex flex-wrap gap-3 md:mt-8">
            <ActionLink href="/register" tone="paper">Create a free account</ActionLink>
            <OpenDemo
              className={actionLink("ink", "border-paper bg-transparent hover:bg-paper hover:text-ink focus-visible:outline-paper")}
              noteClassName="max-w-[30rem]"
            />
          </div>
          <Byline className="mt-8 max-w-[30rem] leading-relaxed [&_a:focus-visible]:outline-paper [&_a]:decoration-paper/60 [&_a:hover]:decoration-paper">
            {REPO_URL && (
              <>
                The code is MIT licensed, with the steps to run your own copy. <a href={REPO_URL}>Read the code</a>
              </>
            )}
          </Byline>
        </div>
        <PrintedReceipt />
      </div>
    </section>
  )
}
