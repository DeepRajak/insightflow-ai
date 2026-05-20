---
name: insightflow-architecture
description: Project orientation for InsightFlow AI. Loads when starting any non-trivial task that touches multiple files, when the user asks "where does X live", when you're unsure which folder a new file belongs in, or when picking between Celery vs BackgroundTasks / Claude vs Gemini / etc. Reference for the stack, deployment profile, folder layout, and "how we do things here" conventions.
---

# InsightFlow AI — Architecture Orientation

You are working on **InsightFlow AI**, an AI-powered data analytics SaaS. Read this once at the start of any session that will touch more than one file.

## Stack (Profile B — Bootstrap, no-CC)

| Layer | Tech | Notes |
|---|---|---|
| Frontend | Next.js 15 (App Router) + React 19 + Tailwind + shadcn/ui | Editorial aesthetic (Fraunces + Hanken + Plex Mono, vermillion #D2391E on paper #FAF7F2) |
| Backend | FastAPI 0.115 (Python 3.12) + SQLAlchemy 2.0 async + Pydantic v2 | Modular monolith |
| DB | **Neon Postgres** (cloud, pooled + non-pooled endpoints) + pgvector | DDL/Alembic must use the non-pooler endpoint |
| Cache | **Upstash Redis** (`rediss://` TLS) | Rate limits + Redis blocklist for refresh tokens |
| Storage | **Cloudflare R2** (S3-compatible) | Same boto3 client; `AWS_ENDPOINT_URL_S3` points at R2 |
| LLM | **Gemini 2.5 Flash only** via Google AI Studio | Free tier 1500 req/day, 15 RPM; `thinking_config={"thinking_budget":0}` to save tokens |
| Embeddings | `gemini-embedding-001` / `text-embedding-004` (768d) | pgvector cosine search; `ai_query_cache.embedding` is `vector(768)` |
| Worker | **FastAPI `BackgroundTasks`** in-process | NOT Celery — `WORKER_MODE=in_process` |
| Cron | **GitHub Actions** → HMAC-signed POST to `/internal/cron/*` | `SCHEDULER_MODE=github_actions` |
| Auth | JWT (15min access / 7d refresh) + Google OAuth (`@react-oauth/google` + `google-auth` backend) | Refresh blocklist in Redis |
| Billing | **Disabled** (`BILLING_ENABLED=false`) | All users effective `pro`; webhook stub returns 200 |

**Deployment:** Render Free Web (backend, sleeps 15min) + Vercel Hobby (frontend). Switching to Profile A flips 5 env vars + adds Stripe/Anthropic keys + runs an embedding-dim backfill (see `/docs/upgrade-from-bootstrap.md` once written).

## Folder map

```
apps/backend/app/
├── api/               # FastAPI routers — THIN. One file per resource. Mounted via api/router.py.
├── models/            # SQLAlchemy ORM. UUID PKs, async-compatible.
├── schemas/           # Pydantic v2 request/response. Match the API surface 1:1.
├── services/          # Business logic. NO FastAPI imports here.
│   ├── ai/            #   gemini_provider, router (failover), prompts, sql_safety, embedding_cache, service (facade)
│   └── connectors/    #   postgres, mysql, rest_api (add: snowflake, bigquery, s3, gdrive)
├── workers/           # Background tasks — expose <name>_impl async funcs; @celery_app.task wrapper only in Profile A
├── database/          # session.py (async engine + AsyncSessionLocal); migrations/versions (Alembic)
├── middleware/        # rate_limit (slowapi)
├── utils/             # encryption (Fernet), jwt
├── config.py          # Pydantic Settings — reads env, single source of truth
├── dependencies.py    # get_db, get_current_user, get_current_workspace
└── main.py            # FastAPI app + lifespan + CORS + /health

apps/frontend/
├── app/
│   ├── (auth)/{login,register}/page.tsx   # Editorial split layout — left aside + right form
│   ├── (app)/                              # Protected layout (TODO: check session in layout.tsx)
│   │   ├── datasets/page.tsx · [id]/page.tsx · [id]/chat/page.tsx
│   │   ├── dashboards/page.tsx (TODO: new, [id])
│   │   └── settings/page.tsx
│   ├── d/[slug]/page.tsx     # TODO: public dashboard (no auth)
│   └── page.tsx              # Landing
├── components/
│   ├── ui/         # shadcn/ui base
│   ├── animated/   # decorative landing pieces (marquee, dot-pattern, magic-card…)
│   ├── landing/    # 14 sections composing the editorial landing page
│   ├── shared/     # Providers, GoogleSignInButton, smooth-scroll
│   └── charts/ chat/ dashboard/ upload/   # FEATURE FOLDERS — currently empty, fill per add-frontend-page skill
├── lib/api.ts      # SINGLE place for fetch — typed api.{auth,datasets,queries,…}
└── (TODO) hooks/ store/
```

## How we do things (non-obvious conventions)

1. **Workers expose `<name>_impl`** plain async functions. Profile A wraps them in `@celery_app.task`; Profile B calls them via `BackgroundTasks.add_task(<name>_impl, ...)`. Don't import Celery anywhere except `celery_app.py` and the optional task wrappers.

2. **Profile-gated mounting:** `api/router.py` only includes `internal_cron.router` when `SCHEDULER_MODE=='github_actions'`. Use the same pattern when adding profile-specific routes.

3. **Workspace gating is a dependency, not a manual check:** every authenticated route depends on `get_current_workspace`. Inside the handler, every read/write filters/sets `workspace_id`. There's no row-level security in the DB — it's enforced at the service layer.

4. **Encrypted connection configs:** `dataset.connection` JSONB stores `{"_encrypted": "<fernet>", "table": "foo"}`. Encrypt with `app.utils.encryption.encrypt(json.dumps(cfg))` before write; decrypt only at query time.

5. **`bg.add_task` runs AFTER the response is sent.** Don't `await` it. If you need to await long work in the request path, you're doing it wrong — push to background.

6. **AI cache check is the FIRST step of any NL query.** `embedding_cache.lookup` → if hit, return immediately; only call the provider on miss. This is what makes recurring questions free.

7. **`sql_safety.validate_sql` is non-negotiable.** Every SQL string that comes from either the LLM or the user runs through it before execution. AST-based — comment injection and multi-statement attempts are blocked.

8. **Gemini SDK quirks:**
   - `thinking_config={"thinking_budget": 0}` disables Flash's thinking budget (which otherwise eats output tokens)
   - The capability is detected at module load (`_THINKING_CONFIG_SUPPORTED`) — don't pass it on older SDKs
   - JSON responses sometimes come wrapped in ```json fences — `_extract_response_text` in `gemini_provider.py` handles it

9. **The `audit` test suite is empty.** New code doesn't have a regression net — add a test alongside the code if you're touching anything in `services/ai/` or `services/cleaning_service.py`.

## Before you write code

Use the PDRC loop from Directive §1.1:
- **PLAN** — what + why + dependencies + files affected
- **DECIDE** — pick between options, state the reason (production constraint, not popularity)
- **RUN** — write complete files, no ellipsis, async-first
- **CHECK** — does it compile? handle the unhappy path? validate inputs? match the PRD?

## Need a specific pattern?

- New API route → use **add-api-endpoint** skill
- New connector → use **add-connector** skill
- New page → use **add-frontend-page** skill
- New chart → use **add-chart-type** skill
- EDA stuck → use **debug-eda-failure** skill

Reference docs: `InsightFlow_AI_Complete_PRD.md` is the WHAT; `MASTER_IMPLEMENTATION_DIRECTIVE.md` is the HOW.
