# Deploying InsightFlow AI — Profile B (no-CC, $0/mo)

Step-by-step deploy of the current codebase to a free Render + Vercel stack with
Neon + Upstash + Cloudflare R2 + GitHub Actions cron. Total time: ~30 min once
you have the service accounts.

---

## 0 · Prerequisites (no credit card required)

Create accounts at — sign up with GitHub OAuth where offered:

| Service | Purpose | Tier |
|---|---|---|
| [Neon](https://neon.tech) | Postgres + pgvector | Free (0.5 GB) |
| [Upstash](https://upstash.com) | Redis (rate limit + blocklist) | Free (256 MB, 500K cmd/mo) |
| [Cloudflare](https://cloudflare.com) | R2 object storage | Free (10 GB, $0 egress) |
| [Google AI Studio](https://aistudio.google.com) | Gemini API key | Free (1500 req/day) |
| [Resend](https://resend.com) | Email (insights digest) | Free (3K/mo) |
| [Sentry](https://sentry.io) | Error tracking | Developer (5K events/mo) |
| [Render](https://render.com) | Backend hosting | Free Web Service (sleeps 15min) |
| [Vercel](https://vercel.com) | Frontend hosting | Hobby (non-commercial) |

---

## 1 · Provision the data layer (10 min)

### 1.1 Neon Postgres

1. Create project `insightflow-bootstrap`
2. SQL editor → run:
   ```sql
   CREATE EXTENSION IF NOT EXISTS pgcrypto;
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
3. Settings → Connection string → copy the **non-pooler** URL → `SYNC_DATABASE_URL`
4. Also copy the pooler URL, change scheme to `postgresql+asyncpg://` and replace `sslmode=require` with `ssl=require` → `DATABASE_URL`

### 1.2 Upstash Redis

1. Create database (any region close to your Render region)
2. Copy the `rediss://` URL → `REDIS_URL`

### 1.3 Cloudflare R2

1. R2 → Create bucket `insightflow-uploads`
2. Manage R2 API Tokens → Create with **Object Read & Write**
3. Set the 5 env vars:
   ```bash
   AWS_ACCESS_KEY_ID=<r2 access key>
   AWS_SECRET_ACCESS_KEY=<r2 secret>
   AWS_S3_BUCKET=insightflow-uploads
   AWS_REGION=auto
   AWS_ENDPOINT_URL_S3=https://<account_id>.r2.cloudflarestorage.com
   ```

### 1.4 Apply migrations

Locally with the Neon URL in `.env`:
```powershell
cd apps/backend
alembic upgrade head
```

Confirm all 4 migrations applied: `0001_initial`, `0002_insights_and_api_keys`,
`0003_dashboards`, `0004_reports`.

---

## 2 · Deploy backend to Render (10 min)

### 2.1 Connect repo

1. New → Web Service → connect GitHub repo
2. Root directory: `apps/backend`
3. Runtime: **Docker** (uses `apps/backend/Dockerfile`)
4. Region: pick the one closest to Neon
5. Instance type: **Free** (`-w 2 --timeout 120` already in CMD)

### 2.2 Environment variables

Paste these into Render's env tab — generate fresh secrets where noted:

```bash
DEPLOYMENT_PROFILE=bootstrap
ENVIRONMENT=production
BILLING_ENABLED=false
WORKER_MODE=in_process
SCHEDULER_MODE=github_actions
EMBEDDING_PROVIDER=google
LLM_DEFAULT_PROVIDER=gemini-flash
LLM_FAILOVER_PROVIDER=gemini-flash

DATABASE_URL=<your asyncpg url from 1.1>
SYNC_DATABASE_URL=<your non-pooler url from 1.1>
REDIS_URL=<your upstash url from 1.2>

AWS_ACCESS_KEY_ID=<r2 key>
AWS_SECRET_ACCESS_KEY=<r2 secret>
AWS_S3_BUCKET=insightflow-uploads
AWS_REGION=auto
AWS_ENDPOINT_URL_S3=https://<account>.r2.cloudflarestorage.com

GOOGLE_GEMINI_API_KEY=<from aistudio.google.com>
GOOGLE_CLIENT_ID=<from console.cloud.google.com for OAuth>
GOOGLE_CLIENT_SECRET=<for backend ID-token verification>

JWT_SECRET_KEY=<openssl rand -hex 32>
ENCRYPTION_KEY=<python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())">
CRON_HMAC_SECRET=<openssl rand -hex 32>

RESEND_API_KEY=<from resend.com>
SENTRY_DSN=<from sentry.io>

FRONTEND_URL=https://<your-vercel-app>.vercel.app
MCP_SERVER_NAME=insightflow
```

### 2.3 Verify

After deploy completes, hit `https://<your-app>.onrender.com/health` — expect:
```json
{ "status": "ok", "db": "ok", "redis": "ok", "profile": "bootstrap" }
```

First boot will be slow (~45s); subsequent requests within 15 min are fast.

---

## 3 · Deploy frontend to Vercel (5 min)

1. Import project → set **Root Directory** to `apps/frontend`
2. Framework: Next.js
3. Environment variables:
   ```bash
   NEXT_PUBLIC_API_URL=https://<your-render-app>.onrender.com
   NEXT_PUBLIC_BILLING_ENABLED=false
   NEXT_PUBLIC_DEPLOYMENT_PROFILE=bootstrap
   NEXT_PUBLIC_MCP_ENDPOINT=https://<your-render-app>.onrender.com/mcp
   NEXT_PUBLIC_GOOGLE_CLIENT_ID=<same OAuth client id>
   NEXTAUTH_URL=https://<your-vercel-app>.vercel.app
   NEXTAUTH_SECRET=<openssl rand -hex 32>
   ```
4. Deploy

### Google OAuth Console

In [Google Cloud Console → Credentials](https://console.cloud.google.com/apis/credentials):

- **Authorized JavaScript origins** → add `https://<your-vercel-app>.vercel.app`
- **Authorized redirect URIs** → leave blank (credential flow, no redirect)
- Save (propagates in ~30s)

---

## 4 · Wire up GitHub Actions cron (3 min)

Repo Settings → Secrets and variables → Actions → add:

```
API_URL=https://<your-render-app>.onrender.com
CRON_HMAC_SECRET=<same value as Render env var>
```

The workflows in `.github/workflows/` will then auto-fire:
- `insights-cron.yml` — hourly / daily / weekly insight scans
- `keepalive.yml` — every 14 min hits `/health` to prevent Render from sleeping
  (uncomment the schedule block to enable — adds ~$0 cost but more wakeups)

Manually trigger once via the Actions tab → `Insights Agent` → `Run workflow`
to verify the HMAC signature lines up.

---

## 5 · Smoke test (5 min)

1. Visit `https://<your-vercel-app>.vercel.app` — landing renders
2. Sign up with Google OR email — redirects to `/datasets`
3. Drop a CSV onto the dropzone — file uploads, status flips to `analyzing` → `ready`
4. Click the dataset → KPIs + AI summary + semantic layer all populated
5. Click "Ask AI" → ask "show top 5 by [some column]" → chart renders inline
6. Click "Pin to dashboard" on the chart result
7. Go to Dashboards → New → drag the pinned chart in → save → share → open in incognito
8. Go to Reports → New → pick the dataset → Generate → download the PDF
9. Click the bell icon in the masthead — insights drawer slides open
10. Hit `https://<your-render-app>.onrender.com/api/mcp/tools` with a Bearer
    API key (create one at Settings) — MCP integration works

---

## 6 · Switching to Profile A later

Three tasks:

1. Provision Profile A services: Render paid worker + Beat, AWS S3, Stripe,
   Anthropic + OpenAI keys, custom domain
2. Re-embed cached questions at the OpenAI 1536d dimension (one-off backfill
   migration — TODO write `0005_ai_cache_to_1536d.py`)
3. Flip env vars on Render:
   ```bash
   DEPLOYMENT_PROFILE=production
   BILLING_ENABLED=true
   WORKER_MODE=celery
   SCHEDULER_MODE=celery_beat
   EMBEDDING_PROVIDER=openai
   LLM_DEFAULT_PROVIDER=claude
   LLM_FAILOVER_PROVIDER=gemini-pro
   ```
   …and add the Stripe price IDs + Anthropic / OpenAI keys.

No application code rewrites required.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| First request takes 45s | Render free-tier cold start | Normal — enable keepalive workflow if intolerable |
| 503 on `/api/billing/checkout` | Billing intentionally disabled | Expected — switch to Profile A to enable |
| `/api/queries/ai` returns 429 | Gemini 15 RPM throttle | Wait 4s and retry; the failover provider is also Flash on Profile B |
| EDA stuck pending | Worker died before task ran | Re-trigger via `POST /api/sources/{id}/reprocess` |
| PDF generation fails | WeasyPrint missing libpango | Check Dockerfile.backend has `libpango-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 libffi-dev` |
| Insights drawer empty | Cron hasn't fired yet | Manually trigger via GH Actions → Insights Agent → Run |
