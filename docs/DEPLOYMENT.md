# Deploying InsightFlow

How to put InsightFlow online on free plans: Render for the API, Vercel for the site, Neon for Postgres, Upstash for Redis,
and Cloudflare R2 for files. It takes about 30 minutes once you have the accounts.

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

1. Create project `insightflow`
2. SQL editor → run:
   ```sql
   CREATE EXTENSION IF NOT EXISTS pgcrypto;
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
3. Settings → Connection string → copy the **non-pooler** URL and change its scheme to `postgresql+psycopg://` → `SYNC_DATABASE_URL`
4. Also copy the pooler URL, change scheme to `postgresql+asyncpg://` and replace `sslmode=require` with `ssl=require` and take out `&channel_binding=require`, which this driver does not accept → `DATABASE_URL`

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

From your own machine, with both addresses from 1.1 set in the same window. Alembic does not read the `.env` at the
top of the project:
```powershell
cd apps/backend
$env:DATABASE_URL = "<your asyncpg url from 1.1>"
$env:SYNC_DATABASE_URL = "<your non-pooler url from 1.1>"
.venv/Scripts/python.exe -m alembic upgrade head
```

Confirm all 9 migrations applied: `0001_initial`, `0002_insights_and_api_keys`,
`0003_dashboards`, `0004_reports`, `0005_evidence_and_investigations`,
`0006_team_goals_guard_delivery`, `0007_document_checks`,
`0008_accounts_and_freshness`, `0009_endings`.

**Updating a running site:** follow [2.4](#24-upgrading-an-existing-deployment).

---

## 2 · Deploy backend to Render (10 min)

### 2.1 Connect repo

1. New → Web Service → connect GitHub repo
2. Root directory: `apps/backend`
3. Runtime: **Docker** (uses `apps/backend/Dockerfile`)
4. Region: the one your database is in. It cannot be changed later, see [2.5](#25-moving-to-another-region)
5. Instance type: **Free** (one worker, and keep it at one: see the note at the end of section 6)

### 2.2 Environment variables

Paste these into Render's env tab — generate fresh secrets where noted:

```bash
ENVIRONMENT=production
SCHEDULER_MODE=github_actions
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
GOOGLE_CLIENT_SECRET=<from the same OAuth client; the Google button does not work without it>

JWT_SECRET_KEY=<openssl rand -hex 32>
ENCRYPTION_KEY=<python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())">
CRON_HMAC_SECRET=<openssl rand -hex 32>

RESEND_API_KEY=<from resend.com, for password reset links and the Brief by email>
EMAIL_FROM=InsightFlow <brief@a-domain-you-verified-in-resend>
SENTRY_DSN=<from sentry.io>

FRONTEND_URL=https://<your-vercel-app>.vercel.app
MCP_SERVER_NAME=insightflow
API_PUBLIC_URL=https://<your-render-app>.onrender.com
CLIENT_IP_HEADER=CF-Connecting-IP
```

### 2.3 Verify

After deploy completes, hit `https://<your-app>.onrender.com/health` — expect:
```json
{ "status": "ok", "db": "ok", "redis": "ok", "profile": "bootstrap", "version": "0.1.0" }
```

First boot will be slow (~45s); subsequent requests within 15 min are fast.

`CLIENT_IP_HEADER` names the header that carries each visitor's address. Without it every signed-out visitor
looks like one person and shares one limit, for example 10 sign-ins a minute. Render answers through
Cloudflare, which always writes `CF-Connecting-IP` itself. Render does not promise this in its documentation,
so check it: `curl -I https://<your-app>.onrender.com/health/live` should show `server: cloudflare`. On a host
without Cloudflare, leave it empty, because a visitor could then write the header and dodge the limits.

### 2.4 Upgrading an existing deployment

1. Run `alembic upgrade head` as in 1.4 **before** the new code starts. Migrations 0005
   to 0009 only add tables, columns and indexes, so the old code keeps working, but the new code fails without them.
2. Open each dataset and choose **Read the file again** (or **Load the latest rows**). That finds private
   columns, and saves the first snapshot that later loads are compared with. Until then, nothing in an
   older dataset is kept from the AI, and its first question after a restart is slow.
3. Everyone stays signed in. Sign-in tokens from before the update keep working until they run out.
4. The server refuses to start with `ENVIRONMENT=production` while `JWT_SECRET_KEY`, `ENCRYPTION_KEY` or
   `CRON_HMAC_SECRET` still has its value from the code. The log names the one that is missing.
5. Connected sources are read again and deliveries go out by the server itself, while it is awake. There is nothing to
   set up: see [section 4](#4--scheduled-checks).

### 2.5 Moving to another region

Every question to the database is a round trip, and one page needs several. When the server and the database are on
different sides of an ocean, that alone can make a page a second or more slower. Render cannot move a service, so you
make a new one and delete the old one. The data stays where it is.

1. See where both are. The Neon address contains its region, such as `ap-southeast-1` for Singapore. Render shows the
   region of a service on its page.
2. Make a new web service as in 2.1, in the region of the database, under another name.
3. Copy every environment variable from the old service, with the same values. `JWT_SECRET_KEY` must stay the same or
   everyone is signed out, and `ENCRYPTION_KEY` must stay the same or saved connections cannot be opened. Set
   `API_PUBLIC_URL` to the new address.
4. Open `/health` on the new address and wait for `"status": "ok"`.
5. In Vercel, set `NEXT_PUBLIC_API_URL` to the new address and deploy again. The site only learns the address when it is
   built, and its security rules allow requests to that address alone.
6. Google needs no change, because its list holds the address of the site and that stays. Assistants that connect over
   MCP need the new address, and so does an uptime service.
7. Try the site. Then delete the old service, so that two servers do not read the same sources and send the same Brief.

---

## 3 · Deploy frontend to Vercel (5 min)

1. Import project → set **Root Directory** to `apps/frontend`
2. Framework: Next.js
3. Environment variables:
   ```bash
   NEXT_PUBLIC_API_URL=https://<your-render-app>.onrender.com
   NEXT_PUBLIC_SITE_URL=https://<your-app>.vercel.app
   NEXT_PUBLIC_GOOGLE_CLIENT_ID=<same OAuth client id>

   # Optional: links to the code and its author in the footer. Leave out if the repository is private.
   NEXT_PUBLIC_REPO_URL=https://github.com/<you>/<repo>
   NEXT_PUBLIC_AUTHOR=<your name>
   NEXT_PUBLIC_AUTHOR_URL=<your site or profile; your GitHub profile is used if this is empty>
   ```
4. Deploy
5. Copy the exact address from the project page in Vercel into `NEXT_PUBLIC_SITE_URL` here and `FRONTEND_URL`
   on Render. Do not guess it from the project name: a short `.vercel.app` name may be someone else's site, and
   password reset links and invites go to `FRONTEND_URL`.

### Google OAuth Console

In [Google Cloud Console → Credentials](https://console.cloud.google.com/apis/credentials):

- **Authorized JavaScript origins** → add `https://<your-vercel-app>.vercel.app`
- To try it on your own machine, also add `http://localhost:3000`
- **Authorized redirect URIs** → leave blank (the popup hands the code straight to the page)
- Save. Google says a change can take from a few minutes to a few hours.

Google's window says "Sign in to continue to" and then the app name from **Google Auth Platform → Branding**.
That name belongs to the whole Google Cloud project, so give InsightFlow a project of its own rather than
borrowing the client of another app.

The button appears as soon as the API has `GOOGLE_CLIENT_ID`. It then needs `GOOGLE_CLIENT_SECRET`
from the same client to finish. If the popup says `origin_mismatch`, the address in the browser is
not on the list above, letter for letter.

---

## 4 · Scheduled checks

The server does these itself. Three minutes after it starts, and then once an hour for as long as it is awake, it reads
the connected sources that are due, looks for changes, sends the Brief where it is due, and deletes demos older than a day.

The free server sleeps after 15 quiet minutes, and nothing wakes it on a timer. So "once a day" means the next time
someone uses the site after a day has passed. What is due comes from the times stored in the database, so a restart
repeats nothing. `IN_PROCESS_SCHEDULE=false` switches it off.

**To have it on time**, keep the server awake: let an uptime service such as UptimeRobot call `/health/live` every 10
minutes. That address touches no database. `/health` does, and calling it on a timer would use up Neon's free compute
hours. The hourly pass asks the database too, so a server that never sleeps uses more of those hours.

**To start the checks from outside instead**, let any scheduler that can run a script send this once an hour with
`hourly`, once a day with `daily` and once a week with `weekly`. The signature is good for ten minutes and is accepted
once. Both may run: neither repeats what the other has done.

```bash
cadence=daily; ts=$(date +%s)
sig=$(printf '%s:%s' "$cadence" "$ts" | openssl dgst -sha256 -hmac "$CRON_HMAC_SECRET" -hex | awk '{print $NF}')
curl --fail-with-body -X POST "$API_URL/api/internal/cron/insights/$cadence" \
  -H "X-Cron-Signature: $sig" -H "X-Cron-Timestamp: $ts" -H "Content-Length: 0"
```

---

## 5 · Smoke test (5 min)

1. Visit `https://<your-vercel-app>.vercel.app`: the landing page opens, and `/example` and `/accuracy` work signed out
2. Press **Open the demo**: the Brief opens with a finding, and a line says when the demo is deleted. Choose **Leave the
   demo** in the account menu
3. Create an account with Google, sign out, and sign in with Google again: both end on the Brief
4. Choose the sample shop: within a minute the Brief says what changed
5. Press **See where it came from**: the investigation opens with its checks and queries. Press **Download PDF**
6. Datasets → **Add data** → drop a CSV: it is read, and its page shows what is in it
7. **Ask** → "Top 5 products by revenue" → a chart, a sentence and the query. Press **Add to a dashboard**
8. Dashboards → **New dashboard** → start from the dataset → **Share** → open the link in a private window
9. Settings → Delivery → send yourself a test
10. Settings → Claude and MCP → create a key and add the server to an assistant with the command shown

---

## 6 · Growing out of the free plans

Use a larger Render server first: more memory allows larger files. To let Claude write the queries, add `ANTHROPIC_API_KEY`
and set `LLM_DEFAULT_PROVIDER=claude` and `LLM_FAILOVER_PROVIDER=gemini-pro`.

Leave `SCHEDULER_MODE=github_actions`. Any other value switches off the address that a schedule calls.

Keep one server process (`WEB_CONCURRENCY=1`). The list of running loads, the rate limits, the AI
limit per minute and the clean-up at start-up all live in that one process. A second one would double
the limits and could mark the first one's running work as failed. To grow, use a larger server first.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| First request takes 45s | Render free-tier cold start | Normal — see section 4 to keep it awake |
| "The AI is busy" | Gemini's free limit per minute, shared by the whole site | Wait a minute. A paid key lifts it |
| "The server restarted while this was running" | Render restarted or ran out of memory | Press **Try again**. If it repeats, the file is too big for 512 MB: lower `MAX_UPLOAD_MB` or use a larger server |
| "PDFs cannot be made on this server yet." | WeasyPrint's system libraries are missing | Check `apps/backend/Dockerfile` has `libpango-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 libffi-dev` |
| No new findings on the Brief | The daily check has not run yet | It runs a few minutes after the server wakes: see section 4 |
