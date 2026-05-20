import { Navbar } from "@/components/landing/navbar"
import { HeroSection } from "@/components/landing/hero"
import { KPITicker } from "@/components/landing/kpi-ticker"
import { Masthead } from "@/components/landing/masthead"
import { CapabilitiesSection } from "@/components/landing/capabilities"
import { AIFlowSection } from "@/components/landing/ai-flow"
import { MethodSection } from "@/components/landing/method"
import { StatsSection } from "@/components/landing/stats"
import { VoicesSection } from "@/components/landing/voices"
import { PricingSection } from "@/components/landing/pricing"
import { FAQSection } from "@/components/landing/faq"
import { CTASection } from "@/components/landing/cta"
import { FooterSection } from "@/components/landing/footer"
import { SmoothScroll } from "@/components/shared/smooth-scroll"

export default function Landing() {
  return (
    <div className="relative min-h-screen overflow-x-hidden bg-background">
      <SmoothScroll />
      <Navbar />
      <main>
        <HeroSection />
        <KPITicker />
        <Masthead />
        <CapabilitiesSection />
        <AIFlowSection />
        <MethodSection />
        <StatsSection />
        <VoicesSection />
        <PricingSection />
        <FAQSection />
        <CTASection />
      </main>
      <FooterSection />
    </div>
  )
}
