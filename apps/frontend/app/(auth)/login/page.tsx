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

export default function LoginPage() {
  const router = useRouter()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [loading, setLoading] = useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setLoading(true)
    try {
      const tokens = await api.auth.login({ email, password })
      setTokens(tokens.access_token, tokens.refresh_token)
      toast.success('Welcome back')
      router.push('/datasets')
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="relative flex min-h-screen flex-col bg-background text-foreground">
      {/* Masthead bar */}
      <header className="border-b border-foreground/20">
        <div className="container flex h-14 items-center justify-between font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
          <Link href="/" className="font-serif text-xl font-medium tracking-tightest normal-case text-foreground">
            Insight<span className="italic text-vermillion">Flow</span>
          </Link>
          <span className="hidden sm:inline">A weekly publication for people who ask their data questions</span>
        </div>
      </header>

      <main className="flex flex-1 items-stretch">
        {/* Left editorial column */}
        <aside className="relative hidden w-1/2 border-r border-foreground/20 lg:flex lg:flex-col lg:justify-between lg:p-12">
          <div className="grain absolute inset-0 opacity-50" />
          <div className="relative">
            <span className="eyebrow">Returning subscriber</span>
            <h1 className="heading-display mt-6 text-5xl leading-section">
              Welcome back.
              <br />
              <span className="italic text-vermillion">What shall we ask today?</span>
            </h1>
          </div>

          <blockquote className="prose-lede relative text-foreground/75">
            <span className="text-vermillion">&ldquo;</span>
            The insight you didn&apos;t know was sitting in your data —
            it&apos;s still there. Just go and pull it.
            <span className="text-vermillion">&rdquo;</span>
            <footer className="mt-4 font-mono text-[10px] not-italic uppercase tracking-[0.18em] text-muted-foreground">
              — From the Editor
            </footer>
          </blockquote>
        </aside>

        {/* Right form column */}
        <div className="relative flex w-full items-center justify-center px-6 py-16 lg:w-1/2">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            className="w-full max-w-sm"
          >
            <span className="eyebrow">Form A — Sign in</span>
            <h2 className="heading-display mt-3 text-3xl leading-section sm:text-4xl">
              Sign in to your{' '}
              <span className="italic text-vermillion">workspace</span>.
            </h2>

            <div className="mt-10">
              <GoogleSignInButton text="signin_with" />
            </div>

            <div className="mt-8 flex items-center gap-3">
              <span className="h-px flex-1 bg-foreground/20" />
              <span className="eyebrow">Or with email</span>
              <span className="h-px flex-1 bg-foreground/20" />
            </div>

            <form onSubmit={submit} className="mt-6 space-y-6">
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
              <Field label="Password">
                <div className="relative">
                  <Input
                    type={showPassword ? 'text' : 'password'}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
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
                {loading ? 'Signing in…' : 'Sign in'}
                <span className="transition-transform group-hover:translate-x-1">→</span>
              </button>
            </form>

            <p className="mt-10 font-mono text-[11px] uppercase tracking-[0.18em] text-muted-foreground">
              Not a subscriber yet?{' '}
              <Link href="/register" className="link text-foreground hover:text-vermillion">
                Subscribe free →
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
