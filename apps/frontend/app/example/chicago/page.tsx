import type { Metadata } from "next"

import { WriteUp } from "@/components/investigation/write-up"
import { ActionLink } from "@/components/landing/action-link"
import { FooterSection } from "@/components/landing/footer"
import { PageHeader } from "@/components/landing/page-header"
import type { SharedInvestigation } from "@/lib/api"
import saved from "@/lib/chicago-investigation.json"

const found = saved as unknown as SharedInvestigation
const out = "font-medium text-ink underline decoration-ink/40 underline-offset-4 hover:decoration-ink"

export const metadata: Metadata = {
  title: "A real one: Chicago, May 2013",
  description: "InsightFlow was given 73,000 rows of public train data and no hints. Nine stations had closed that week. This is what it wrote.",
  alternates: { canonical: "/example/chicago" },
}

/** The same engine on public data, in a week where what happened is known. Written by scripts/build_example.py. */
export default function ChicagoPage() {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <PageHeader here="/example" />
      <main className="container min-h-[80vh] flex-1 py-8 md:py-12">
        <WriteUp
          result={found.result}
          byline={
            <>
              <p className="font-medium text-ink">Real data: rides on the Chicago &ldquo;L&rdquo;, by station and day.</p>
              <p className="mt-1 max-w-2xl">
                On 19 May 2013 the south end of the Red Line{" "}
                <a href="https://lapi.transitchicago.com/redsouth/" className={out}>closed for rebuilding</a>, with its nine
                stations. InsightFlow got the public figures up to the week after and was told nothing. No AI was used.
              </p>
            </>
          }
          receipts="The queries this page was written from, each with its result."
        >
          <section className="grid gap-x-14 gap-y-6 border-t border-ink pt-10 lg:grid-cols-12">
            <h2 className="heading-display text-4xl lg:col-span-5">How to read this</h2>
            <div className="space-y-4 text-lg leading-relaxed lg:col-span-7">
              <p>
                It found the nine stations, and the one on the next line where many of their passengers went. It did not find
                out why. Nothing in the data says so, and it never guesses.
              </p>
              <p>
                This is one week, picked because everyone knows what happened in it. It shows that the method works outside
                a made-up shop. How often it is right is <a href="/accuracy" className={out}>measured separately</a>.
              </p>
              <p className="text-sm text-ink-mute">
                The figures come from{" "}
                <a href="https://data.cityofchicago.org/d/5neh-572f" className={out}>the City of Chicago&rsquo;s open data</a>.
                This site provides applications using data that has been modified for use from its original source,
                www.cityofchicago.org, the official website of the City of Chicago. The City of Chicago makes no claims as to
                the content, accuracy, timeliness, or completeness of any of the data provided at this site. The data provided
                at this site is subject to change at any time. It is understood that the data provided at this site is being
                used at one&rsquo;s own risk.
              </p>
            </div>
          </section>
          <section className="mt-16 flex flex-wrap gap-3">
            <ActionLink href="/register">Try it on your own file</ActionLink>
            <ActionLink href="/accuracy" tone="outline">See how often it is right</ActionLink>
          </section>
        </WriteUp>
      </main>
      <FooterSection />
    </div>
  )
}
