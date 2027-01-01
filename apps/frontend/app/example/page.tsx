import type { Metadata } from "next"
import Link from "next/link"

import { WriteUp } from "@/components/investigation/write-up"
import { ActionLink } from "@/components/landing/action-link"
import { FooterSection } from "@/components/landing/footer"
import { PageHeader } from "@/components/landing/page-header"
import type { SharedInvestigation } from "@/lib/api"
import saved from "@/lib/example-investigation.json"

const example = saved as unknown as SharedInvestigation

export const metadata: Metadata = {
  title: "An example investigation",
  description: `${example.title}. A complete example from a made-up shop: the finding, the checks, the queries and what each one returned.`,
  alternates: { canonical: "/example" },
}

/** One finished investigation of a made-up shop, saved with the site. It needs no account and no server. */
export default function ExamplePage() {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <PageHeader here="/example" />
      <main className="container min-h-[80vh] flex-1 py-8 md:py-12">
        <WriteUp
          result={example.result}
          byline={
            <>
              <p className="font-medium text-ink">An example. The shop is made up.</p>
              <p className="mt-1">
                InsightFlow was given 32 weeks of its orders and asked what changed. This is the page it wrote
                {example.result.story.written_by === "rules" && ", without any AI"}.
                {" "}There is also <Link href="/example/chicago" className="font-medium text-ink underline decoration-ink/40 underline-offset-4 hover:decoration-ink">one from real data</Link>.
              </p>
            </>
          }
          receipts="The queries this page was written from, each with its result."
        >
          <section className="flex flex-wrap items-center justify-between gap-x-10 gap-y-6 border-t border-ink pt-10">
            <h2 className="heading-display max-w-[16ch] text-4xl md:text-5xl">Now see what it finds in yours.</h2>
            <div className="flex flex-wrap gap-3">
              <ActionLink href="/register">Try it on your own file</ActionLink>
              <ActionLink href="/accuracy" tone="outline">Hide a change and test it</ActionLink>
            </div>
          </section>
        </WriteUp>
      </main>
      <FooterSection />
    </div>
  )
}
