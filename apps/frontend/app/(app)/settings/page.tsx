'use client'

import Link from 'next/link'
import { useState } from 'react'
import { Activity, ArrowRight, Check, Copy, Cpu, Database, Key, Loader2, Plus, Trash2, Zap } from 'lucide-react'
import { toast } from 'sonner'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useCurrentUser } from '@/hooks/use-current-user'
import { api, ApiError } from '@/lib/api'

type ApiKey = { id: string; name: string; prefix: string; last_used_at: string | null; created_at: string }

export default function SettingsPage() {
  const { user } = useCurrentUser()
  const qc = useQueryClient()
  const [newKeyName, setNewKeyName] = useState('')
  const [revealedKey, setRevealedKey] = useState<{ id: string; plaintext: string } | null>(null)
  const [copied, setCopied] = useState(false)

  const { data: apiKeys, isLoading: keysLoading } = useQuery<ApiKey[]>({
    queryKey: ['api-keys'],
    queryFn: api.apiKeys.list,
  })

  const createKey = useMutation({
    mutationFn: (name: string) => api.apiKeys.create({ name }),
    onSuccess: (data) => {
      setRevealedKey({ id: data.id, plaintext: data.plaintext })
      setNewKeyName('')
      qc.invalidateQueries({ queryKey: ['api-keys'] })
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not create key'),
  })

  const deleteKey = useMutation({
    mutationFn: (id: string) => api.apiKeys.delete(id),
    onSuccess: () => {
      toast.success('Key revoked')
      qc.invalidateQueries({ queryKey: ['api-keys'] })
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not revoke key'),
  })

  async function copyKey(text: string) {
    await navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  return (
    <div className="space-y-10">
      {/* Masthead */}
      <header className="border-b border-foreground/20 pb-6">
        <span className="eyebrow">Volume I · Section IV</span>
        <h1 className="heading-display mt-2 text-5xl leading-heading sm:text-6xl">
          The <span className="italic text-vermillion">Settings</span>
        </h1>
        <p className="prose-lede mt-3 text-muted-foreground">
          Your workspace, plan, and deployment profile.
        </p>
      </header>

      <div className="grid gap-6 lg:grid-cols-2">
        <InfoSection title="Deployment" icon={Cpu} eyebrow="Stack configuration">
          <InfoRow label="Profile" value="bootstrap" pill />
          <InfoRow label="LLM provider" value="Gemini 2.5 Flash" />
          <InfoRow label="Embeddings" value="Google · 768d" />
          <InfoRow label="Worker mode" value="in_process" />
        </InfoSection>

        <InfoSection title="Infrastructure" icon={Database} eyebrow="Runtime services">
          <InfoRow label="Database" value="Neon Postgres" />
          <InfoRow label="Cache" value="Upstash Redis" />
          <InfoRow label="Storage" value="Cloudflare R2" />
          <InfoRow label="Vector store" value="pgvector 0.8.0" />
        </InfoSection>

        <InfoSection title="Account" icon={Activity} eyebrow="Your subscription">
          {user ? (
            <>
              <InfoRow label="Name" value={user.name || '—'} />
              <InfoRow label="Email" value={user.email} />
              <InfoRow label="Plan" value={user.plan || 'free'} pill />
              <div className="py-3">
                <Link
                  href="/settings/billing"
                  className="eyebrow inline-flex items-center gap-1 text-muted-foreground transition-colors hover:text-foreground"
                >
                  View billing & plans <ArrowRight className="h-3 w-3" />
                </Link>
              </div>
            </>
          ) : (
            <div className="space-y-3 py-2">
              {([0.66, 0.5, 0.33] as const).map((w, i) => (
                <div
                  key={i}
                  className="h-3 animate-pulse bg-foreground/10"
                  style={{ width: `${w * 100}%` }}
                />
              ))}
            </div>
          )}
        </InfoSection>

        <InfoSection title="API access" icon={Key} eyebrow="MCP & external agents">
          {/* One-time revealed key banner */}
          {revealedKey && (
            <div className="my-3 border border-vermillion bg-paper-soft p-4">
              <span className="eyebrow text-vermillion">Save this key — it won&apos;t be shown again</span>
              <div className="mt-2 flex items-center gap-2">
                <code className="flex-1 break-all font-mono text-[11px] text-foreground">
                  {revealedKey.plaintext}
                </code>
                <button
                  onClick={() => copyKey(revealedKey.plaintext)}
                  className="shrink-0 grid h-8 w-8 place-items-center border border-foreground/30 transition-colors hover:border-foreground"
                  aria-label="Copy key"
                >
                  {copied ? <Check className="h-3 w-3 text-forest" /> : <Copy className="h-3 w-3" />}
                </button>
              </div>
              <button
                onClick={() => setRevealedKey(null)}
                className="mt-2 eyebrow text-muted-foreground underline underline-offset-2 hover:text-foreground"
              >
                I&apos;ve saved it, dismiss
              </button>
            </div>
          )}

          {/* Existing keys */}
          {keysLoading ? (
            <div className="space-y-2 py-3">
              {[0, 1].map((i) => (
                <div key={i} className="h-10 animate-pulse bg-foreground/10" />
              ))}
            </div>
          ) : apiKeys?.length ? (
            <ul className="divide-y divide-foreground/10">
              {apiKeys.map((k) => (
                <li key={k.id} className="flex items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="truncate font-mono text-xs text-foreground">{k.name}</p>
                    <p className="eyebrow text-muted-foreground">
                      {k.prefix}•••• · {k.last_used_at ? `last used ${new Date(k.last_used_at).toLocaleDateString()}` : 'never used'}
                    </p>
                  </div>
                  <button
                    onClick={() => deleteKey.mutate(k.id)}
                    disabled={deleteKey.isPending}
                    aria-label="Revoke key"
                    className="grid h-8 w-8 shrink-0 place-items-center border border-foreground/20 text-muted-foreground transition-colors hover:border-destructive hover:bg-destructive hover:text-white"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="py-3 font-serif text-sm italic text-muted-foreground">No API keys yet.</p>
          )}

          {/* Create new key */}
          <form
            onSubmit={(e) => {
              e.preventDefault()
              if (newKeyName.trim()) createKey.mutate(newKeyName.trim())
            }}
            className="flex gap-2 py-3"
          >
            <input
              value={newKeyName}
              onChange={(e) => setNewKeyName(e.target.value)}
              placeholder="Key name, e.g. Claude Desktop"
              className="flex-1 border-0 border-b border-foreground/30 bg-transparent px-0 py-1 font-mono text-xs placeholder:text-muted-foreground focus:border-vermillion focus:outline-none"
            />
            <button
              type="submit"
              disabled={createKey.isPending || !newKeyName.trim()}
              className="inline-flex items-center gap-1.5 border border-foreground bg-foreground px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.18em] text-background transition-colors hover:bg-vermillion hover:border-vermillion disabled:opacity-50"
            >
              {createKey.isPending ? <Loader2 className="h-3 w-3 animate-spin" /> : <Plus className="h-3 w-3" />}
              Create
            </button>
          </form>
        </InfoSection>
      </div>

      {/* Free-tier callout */}
      <section className="border-l-2 border-vermillion bg-paper-soft p-6">
        <div className="flex items-start gap-3">
          <Zap className="mt-0.5 h-4 w-4 shrink-0 text-vermillion" />
          <div>
            <span className="eyebrow">Free-tier limits · Bootstrap profile</span>
            <p className="mt-2 font-serif text-base italic leading-relaxed text-muted-foreground">
              Stripe billing disabled. Soft ceiling of 200 AI queries/workspace/day to protect
              Gemini free-tier quota.{' '}
              <Link href="/settings/billing" className="link not-italic hover:text-vermillion">
                View plan comparison →
              </Link>
            </p>
          </div>
        </div>
      </section>
    </div>
  )
}

function InfoSection({
  title,
  icon: Icon,
  eyebrow,
  children,
}: {
  title: string
  icon: React.ComponentType<{ className?: string }>
  eyebrow: string
  children: React.ReactNode
}) {
  return (
    <section className="border border-foreground/20 bg-paper-card">
      <header className="flex items-center gap-3 border-b border-foreground/15 px-5 py-4">
        <Icon className="h-4 w-4 text-vermillion" />
        <div>
          <span className="eyebrow block">{eyebrow}</span>
          <h2 className="heading-section text-xl leading-section">
            {title}
          </h2>
        </div>
      </header>
      <div className="divide-y divide-foreground/10 px-5">{children}</div>
    </section>
  )
}

function InfoRow({ label, value, pill }: { label: string; value: string; pill?: boolean }) {
  return (
    <div className="flex items-center justify-between py-3">
      <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
        {label}
      </span>
      {pill ? (
        <span className="border border-foreground/20 px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.18em] text-foreground">
          {value}
        </span>
      ) : (
        <span className="font-mono text-xs text-foreground">{value}</span>
      )}
    </div>
  )
}
