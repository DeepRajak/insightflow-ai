'use client'

import { useEffect, useState } from 'react'
import { Cpu, Database, Key, Activity, Zap } from 'lucide-react'
import { api, type User } from '@/lib/api'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Separator } from '@/components/ui/separator'
import { Skeleton } from '@/components/ui/skeleton'

export default function SettingsPage() {
  const [user, setUser] = useState<User | null>(null)
  useEffect(() => {
    api.auth.me().then(setUser).catch(() => {})
  }, [])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">Settings</h1>
        <p className="mt-1 text-sm text-muted-foreground">Your workspace, plan, and deployment profile.</p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Cpu className="h-4 w-4 text-primary" />
              Deployment
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Row label="Profile">
              <Badge>bootstrap</Badge>
            </Row>
            <Separator />
            <Row label="LLM provider">Gemini Flash 2.5</Row>
            <Separator />
            <Row label="Embeddings">Google · 768d</Row>
            <Separator />
            <Row label="Worker mode">in_process</Row>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Database className="h-4 w-4 text-primary" />
              Infrastructure
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Row label="Database">Neon Postgres</Row>
            <Separator />
            <Row label="Cache">Upstash Redis</Row>
            <Separator />
            <Row label="Storage">MinIO (local)</Row>
            <Separator />
            <Row label="Vector store">pgvector 0.8.0</Row>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Activity className="h-4 w-4 text-primary" />
              Account
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {user ? (
              <>
                <Row label="Name">{user.name || '—'}</Row>
                <Separator />
                <Row label="Email">{user.email}</Row>
                <Separator />
                <Row label="Plan">
                  <Badge variant="secondary">{user.plan || 'free'}</Badge>
                </Row>
              </>
            ) : (
              <div className="space-y-2">
                <Skeleton className="h-4 w-2/3" />
                <Skeleton className="h-4 w-1/2" />
                <Skeleton className="h-4 w-1/3" />
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Key className="h-4 w-4 text-primary" />
              API access
            </CardTitle>
            <CardDescription>
              Expose your workspace to Claude Desktop, Cursor, or any MCP-compatible agent.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-muted-foreground">
              API key management UI coming soon. For now, use the{' '}
              <code className="rounded bg-secondary px-1.5 py-0.5 text-xs">POST /api/keys</code> endpoint directly.
            </p>
          </CardContent>
        </Card>
      </div>

      <Card className="bg-gradient-to-br from-primary/5 to-card">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Zap className="h-4 w-4 text-primary" />
            Free-tier limits
          </CardTitle>
          <CardDescription>
            Bootstrap profile · Stripe billing disabled. Soft ceiling of 200 AI queries/workspace/day to protect
            Gemini free-tier quota. Upgrade to Profile A to enable usage-based billing.
          </CardDescription>
        </CardHeader>
      </Card>
    </div>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium">{children}</span>
    </div>
  )
}
