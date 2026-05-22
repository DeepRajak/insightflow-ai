'use client'

import Link from 'next/link'
import { ArrowLeft, CheckCircle2, Zap } from 'lucide-react'

import { useCurrentUser } from '@/hooks/use-current-user'

const BILLING_ENABLED = process.env.NEXT_PUBLIC_BILLING_ENABLED === 'true'

const PLAN_FEATURES = {
  free: ['3 data sources', '10 MB file limit', '50 AI queries / month', '3 dashboards', 'In-app insights only'],
  pro: ['10 data sources', '500 MB file limit', '1,000 AI queries / month', '20 dashboards', 'Email insights', 'DB connectors', 'PDF exports (5/mo)', '1 MCP API key'],
  business: ['Unlimited sources', '2 GB file limit', '10,000 AI queries / month', 'Unlimited dashboards', 'Email + Slack insights', 'Warehouse connectors (Snowflake, BigQuery)', 'Unlimited PDF exports', '10 MCP API keys'],
} as const

export default function BillingPage() {
  const { user } = useCurrentUser()
  const currentPlan = user?.plan ?? 'free'

  if (!BILLING_ENABLED) {
    return (
      <div className="space-y-10">
        <header className="border-b border-foreground/20 pb-6">
          <Link
            href="/settings"
            className="eyebrow mb-4 inline-flex items-center gap-1 text-muted-foreground transition-colors hover:text-foreground"
          >
            <ArrowLeft className="h-3 w-3" /> Back to settings
          </Link>
          <h1
            className="heading-display mt-2 text-5xl leading-[0.95] tracking-tightest sm:text-6xl"
          >
            The <span className="italic text-vermillion">Billing</span>
          </h1>
        </header>

        <section className="border-l-2 border-vermillion bg-paper-soft p-6">
          <div className="flex items-start gap-3">
            <Zap className="mt-0.5 h-4 w-4 shrink-0 text-vermillion" />
            <div>
              <span className="eyebrow">Billing disabled · Bootstrap profile</span>
              <p className="mt-2 font-serif text-base italic leading-relaxed text-muted-foreground">
                Stripe billing is disabled in this deployment. All features are available within the
                shared ceiling of{' '}
                <strong className="not-italic text-foreground">200 AI queries / workspace / day</strong>{' '}
                to protect the shared Gemini free-tier quota. To enable paid plans, switch to
                Profile A (production deployment).
              </p>
            </div>
          </div>
        </section>

        <section className="space-y-4">
          <span className="eyebrow">Plan comparison — for reference</span>
          <div className="grid gap-4 sm:grid-cols-3">
            {(['free', 'pro', 'business'] as const).map((plan) => (
              <div
                key={plan}
                className="border border-foreground/20 bg-paper-card p-5"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-foreground">
                    {plan}
                  </span>
                  <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
                    {plan === 'free' ? '$0' : plan === 'pro' ? '$19 / mo' : '$49 / mo'}
                  </span>
                </div>
                <ul className="mt-4 space-y-2">
                  {PLAN_FEATURES[plan].map((f) => (
                    <li key={f} className="flex items-start gap-2">
                      <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-forest" />
                      <span className="font-serif text-sm leading-snug text-muted-foreground">{f}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </section>
      </div>
    )
  }

  // Profile A — billing enabled (Stripe checkout flow)
  return (
    <div className="space-y-10">
      <header className="border-b border-foreground/20 pb-6">
        <Link
          href="/settings"
          className="eyebrow mb-4 inline-flex items-center gap-1 text-muted-foreground transition-colors hover:text-foreground"
        >
          <ArrowLeft className="h-3 w-3" /> Back to settings
        </Link>
        <h1
          className="heading-display mt-2 text-5xl leading-[0.95] tracking-tightest sm:text-6xl"
        >
          The <span className="italic text-vermillion">Billing</span>
        </h1>
        <p className="mt-3 max-w-xl font-serif text-base italic leading-relaxed text-muted-foreground">
          Current plan:{' '}
          <span className="not-italic font-mono text-[11px] uppercase tracking-[0.18em] border border-foreground/30 px-2 py-0.5 text-foreground">
            {currentPlan}
          </span>
        </p>
      </header>

      <div className="grid gap-4 sm:grid-cols-3">
        {(['free', 'pro', 'business'] as const).map((plan) => {
          const isCurrent = currentPlan === plan
          return (
            <div
              key={plan}
              className={`border bg-paper-card p-5 ${isCurrent ? 'border-vermillion' : 'border-foreground/20'}`}
            >
              <div className="flex items-center justify-between">
                <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-foreground">
                  {plan}
                </span>
                {isCurrent && (
                  <span className="eyebrow border border-vermillion px-2 py-0.5 text-vermillion">
                    current
                  </span>
                )}
              </div>
              <div className="mt-1 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
                {plan === 'free' ? '$0' : plan === 'pro' ? '$19 / mo' : '$49 / mo'}
              </div>

              <ul className="mt-4 space-y-2">
                {PLAN_FEATURES[plan].map((f) => (
                  <li key={f} className="flex items-start gap-2">
                    <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-forest" />
                    <span className="font-serif text-sm leading-snug text-muted-foreground">{f}</span>
                  </li>
                ))}
              </ul>

              {!isCurrent && plan !== 'free' && (
                <button
                  onClick={() => {
                    window.location.href = `/api/billing/checkout?plan=${plan}`
                  }}
                  className="mt-6 w-full border border-foreground bg-foreground py-2.5 font-mono text-[10px] uppercase tracking-[0.2em] text-background transition-colors hover:bg-vermillion hover:border-vermillion"
                >
                  Upgrade to {plan}
                </button>
              )}
              {!isCurrent && plan === 'free' && currentPlan !== 'free' && (
                <button
                  onClick={() => {
                    window.location.href = `/api/billing/portal`
                  }}
                  className="mt-6 w-full border border-foreground/30 py-2.5 font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground transition-colors hover:border-foreground hover:text-foreground"
                >
                  Manage subscription
                </button>
              )}
            </div>
          )
        })}
      </div>
    </div>
  )
}
