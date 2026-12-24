import type { Metadata } from "next"
import { CheckDocumentSection } from "@/components/landing/check-document"
import { CTASection } from "@/components/landing/cta"
import { EvidenceSection } from "@/components/landing/evidence"
import { FAQSection } from "@/components/landing/faq"
import { FooterSection } from "@/components/landing/footer"
import { Investigation } from "@/components/landing/investigation"
import { KeptPrivateSection } from "@/components/landing/kept-private"
import { MeasuredSection } from "@/components/landing/measured"
import { Navbar } from "@/components/landing/navbar"
import { WakeServer } from "@/components/landing/wake-server"
import { SmoothScroll } from "@/components/shared/smooth-scroll"
import { AUTHOR, AUTHOR_URL, REPO_URL, SITE_DESCRIPTION, SITE_URL } from "@/lib/site"

export const metadata: Metadata = { alternates: { canonical: "/" } }

/** Only what is true today: a free web application, open source when the address of the code is known. */
const ABOUT = {
  "@context": "https://schema.org",
  "@type": "WebApplication",
  name: "InsightFlow",
  url: SITE_URL,
  description: SITE_DESCRIPTION,
  applicationCategory: "BusinessApplication",
  operatingSystem: "Any",
  browserRequirements: "Requires JavaScript",
  offers: { "@type": "Offer", price: 0, priceCurrency: "USD" },
  ...(AUTHOR && { author: { "@type": "Person", name: AUTHOR, ...(AUTHOR_URL && { url: AUTHOR_URL }) } }),
  ...(REPO_URL && { license: "https://opensource.org/license/mit", sameAs: REPO_URL }),
}

export default function Landing() {
  return (
    // clip, never hidden: a scroll container here would stop the pinned story from sticking
    <div className="relative min-h-screen overflow-x-clip bg-background">
      <SmoothScroll />
      <WakeServer />
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(ABOUT) }} />
      <a
        href="#evidence"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:bg-ink focus:px-4 focus:py-3 focus:text-paper"
      >
        Skip the animated story
      </a>
      <Navbar />
      <main>
        <Investigation />
        <EvidenceSection />
        <CheckDocumentSection />
        <MeasuredSection />
        <KeptPrivateSection />
        <FAQSection />
        <CTASection />
      </main>
      <FooterSection />
    </div>
  )
}
