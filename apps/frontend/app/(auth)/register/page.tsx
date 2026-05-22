'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import Link from 'next/link'
import { motion } from 'framer-motion'
import { Eye, EyeOff } from 'lucide-react'
import { toast } from 'sonner'
import { api, ApiError, setTokens } from '@/lib/api'
import { Input } from '@/components/ui/input'
import { GoogleSignInButton } from '@/components/shared/google-sign-in'

const PERKS = [
  { n: 'I',   label: '200 AI queries per day' },
  { n: 'II',  label: '50 MB upload limit' },
  { n: 'III', label: 'Public shareable dashboards' },
  { n: 'IV',  label: 'MCP API for Claude Desktop & Cursor' },
]

export default function RegisterPage() {
  const router = useRouter()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [loading, setLoading] = useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setLoading(true)
    try {
      const tokens = await api.auth.register({ name, email, password })
      setTokens(tokens.access_token, tokens.refresh_token)
      toast.success('Welcome — let's find some insights')
      router.push('/datasets')
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Registration failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="relative flex min-h-screen flex-col bg-background text-foreground">
      <header className="border-b border-foreground/20">
        <div className="container flex h-14 items-center justify-between font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
          <Link href="/" className="font-serif text-xl font-medium tracking-tightest normal-case text-foreground">
            Insight<span className="italic text-vermillion">Flow</span>
          </Link>
          <span className="hidden sm:inline">Volume I · Nº 01 · Established 2026</span>
        </div>
      </header>

      <main className="flex flex-1 items-stretch">
        <aside className="relative hidden w-1/2 border-r border-foreground/20 bg-paper-soft p-12 dark:bg-secondary lg:flex lg:flex-col lg:justify-between">
          <div className="grain absolute inset-0 opacity-50" />
          <div className="relative">
            <span className="eyebrow">A free subscription</span>
            <h1 className="heading-display mt-6 text-5xl leading-section">
              Begin asking your data{' '}
              <span className="italic text-vermillion">better questions.</span>
            </h1>
            <p className="mt-6 max-w-md text-base italic leading-relaxed text-foreground/70">
              No credit card. Free forever on the bootstrap profile. Thirty seconds to sign up, and
              the first answer arrives in under a minute.
            </p>
          </div>

          <div className="relative">
            <span className="eyebrow">Issued with every subscription</span>
            <ul className="mt-4 space-y-3">
              {PERKS.map((p) => (
                <li key={p.n} className="flex items-baseline gap-4">
                  <span className="font-serif text-xl italic text-vermillion">
                    Nº {p.n}
                  </span>
                  <span className="text-base">{p.label}</span>
                </li>
              ))}
            </ul>
          </div>
        </aside>

        <div className="relative flex w-full items-center justify-center px-6 py-16 lg:w-1/2">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            className="w-full max-w-sm"
          >
            <span className="eyebrow">Form B — Subscribe</span>
            <h2 className="heading-display mt-3 text-3xl leading-section sm:text-4xl">
              Create your{' '}
              <span className="italic text-vermillion">account</span>.
            </h2>

            <div className="mt-10">
              <GoogleSignInButton text="signup_with" />
            </div>

            <div className="mt-8 flex items-center gap-3">
              <span className="h-px flex-1 bg-foreground/20" />
              <span className="eyebrow">Or with email</span>
              <span className="h-px flex-1 bg-foreground/20" />
            </div>

            <form onSubmit={submit} className="mt-6 space-y-6">
              <Field label="Name">
                <Input
                  placeholder="Ada Lovelace"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  autoComplete="name"
                  className="h-12 rounded-none border-0 border-b-2 border-foreground/30 bg-transparent px-0 text-base shadow-none focus-visible:border-vermillion focus-visible:ring-0"
                />
              </Field>
              <Field label="Email">
                <Input
                  type="email"
                  placeholder="you@example.com"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  autoComplete="email"
                  className="h-12 rounded-none border-0 border-b-2 border-foreground/30 bg-transparent px-0 text-base shadow-none focus-visible:border-vermillion focus-visible:ring-0"
                />
              </Field>
              <Field label="Password (8+ chars)">
                <div className="relative">
                  <Input
                    type={showPassword ? 'text' : 'password'}
                    required
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="new-password"
                    className="h-12 rounded-none border-0 border-b-2 border-foreground/30 bg-transparent px-0 pr-8 text-base shadow-none focus-visible:border-vermillion focus-visible:ring-0"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-0 top-1/2 -translate-y-1/2 p-1 text-muted-foreground transition-colors hover:text-foreground"
                  >
                    {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </Field>

              <button
                type="submit"
                disabled={loading}
                className="group inline-flex w-full items-center justify-between gap-2 border border-foreground bg-foreground px-6 py-4 font-mono text-[11px] uppercase tracking-[0.18em] text-background transition-colors hover:bg-vermillion hover:border-vermillion disabled:opacity-50"
              >
                {loading ? 'Creating…' : 'Subscribe — free forever'}
                <span className="transition-transform group-hover:translate-x-1">→</span>
              </button>
            </form>

            <p className="mt-10 font-mono text-[11px] uppercase tracking-[0.18em] text-muted-foreground">
              Already a subscriber?{' '}
              <Link href="/login" className="link text-foreground hover:text-vermillion">
                Sign in →
              </Link>
            </p>
          </motion.div>
        </div>
      </main>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="eyebrow">{label}</span>
      <div className="mt-2">{children}</div>
    </label>
  )
}
