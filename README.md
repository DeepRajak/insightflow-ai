# InsightFlow AI

> AI-powered data analytics SaaS. Upload data, ask in plain English, get a chart
> + insight + the SQL trail to prove it. Plus a proactive insights agent and an
> MCP server so external AI agents can use your workspace as a tool.

![Profile B — Bootstrap, $0/mo](https://img.shields.io/badge/profile-bootstrap-vermillion)
![Backend: FastAPI 0.115](https://img.shields.io/badge/backend-FastAPI%200.115-blue)
![Frontend: Next.js 15](https://img.shields.io/badge/frontend-Next.js%2015-black)

---

## Quick links

| | |
|---|---|
| 📘 [Product PRD](./InsightFlow_AI_Complete_PRD.md) | Full feature spec (v3.0) |
| 🛠️ [Build Directive](./MASTER_IMPLEMENTATION_DIRECTIVE.md) | How to build each phase |
| 🚀 [Deploy Guide](./DEPLOY.md) | Profile B deployment (no-CC, $0/mo) |
| 🧩 [Project Skills](./SKILLS.md) | Claude Code skills for ongoing dev |
| 🧪 [Backend tests](./apps/backend/tests/) | pytest + sqlparse fuzz suite |

---

## What's in the box

**For end users**
- 📁 Upload CSV / XLSX / Parquet, or connect Postgres / MySQL / REST API
- ⚡ Auto-cleaned + EDA-analyzed + semantic layer in < 30 s
- 💬 Chat with your data — NL → SQL → chart + insight, all cached
- 📊 8 chart types (bar, line, area, pie, scatter, histogram, heatmap, box)
- 🎨 Drag-and-drop dashboard builder with public share links
- 📄 PDF report generator (executive summary + KPIs + insights + preview)
- 🔔 Proactive insights — anomalies + trends pushed on a schedule
- 🔌 MCP server — use your workspace from Claude Desktop, Cursor, etc.

**For developers**
- Modular monolith (FastAPI services + Next.js App Router)
- Profile-gated runtime (`bootstrap` ↔ `production` via env vars)
- pgvector query cache + Anthropic-style prompt caching (when Profile A)
- AST-based SQL safety (sqlparse, not regex) with fuzz tests
- 8 reusable chart components, 6 dashboard widget types
- 12 hooks for TanStack Query state
- 6 Claude Code skills encoding the build conventions

---

## Local development

```powershell
git clone <repo-url>
cd insightflow-ai
Copy-Item .env.example .env
# Edit .env — minimum required: GOOGLE_GEMINI_API_KEY + JWT_SECRET_KEY + ENCRYPTION_KEY

docker compose -f docker/docker-compose.yml up -d
docker compose -f docker/docker-compose.yml exec backend alembic upgrade head

# Frontend: http://localhost:3000
# Backend:  http://localhost:8000  (docs at /docs)
# MinIO:    http://localhost:9001  (minioadmin / minioadmin)
```

After installing new frontend deps (dnd-kit, monaco):
```powershell
docker compose -f docker/docker-compose.yml exec frontend npm install --legacy-peer-deps
```

After installing new backend deps (aiosqlite for tests):
```powershell
docker compose -f docker/docker-compose.yml exec backend pip install -r requirements.txt
```

Run tests:
```powershell
docker compose -f docker/docker-compose.yml exec backend pytest -v
```

---

## Architecture

```
apps/
├── backend/                # FastAPI 0.115 + SQLAlchemy 2.0 async
│   ├── app/api/            # 12 routers — auth, datasets, queries, dashboards, reports, …
│   ├── app/services/       # business logic (no FastAPI imports)
│   │   ├── ai/             # multi-provider router + prompts + sql_safety + cache
│   │   ├── connectors/     # postgres, mysql, rest_api (snowflake, bigquery TODO)
│   │   └── pdf_service.py  # WeasyPrint + Jinja2
│   ├── app/workers/        # in-process BackgroundTasks (eda, insights, report)
│   ├── app/models/         # SQLAlchemy ORM (12 tables incl. reports)
│   ├── app/templates/      # report.html (Jinja2 single-column A4)
│   └── tests/              # pytest — auth API, sqlparse fuzz, cleaning service
│
├── frontend/               # Next.js 15 + React 19 + Tailwind + shadcn/ui
│   ├── app/(auth)/         # login + register (Google OAuth wired)
│   ├── app/(app)/          # protected — datasets, dashboards, reports, settings
│   ├── app/d/[slug]/       # public dashboard view
│   ├── components/
│   │   ├── charts/         # ChartRenderer + 8 chart types (SVG heatmap/box)
│   │   ├── chat/           # ChatPanel + AssistantMessage + ConfidenceBadge
│   │   ├── upload/         # Dropzone + ConnectorSelector + DB/API modals
│   │   ├── dashboard/      # dnd-kit canvas + 4 widget types
│   │   ├── insights/       # InsightsDrawer + InsightCard
│   │   └── landing/        # 14 editorial sections composing /
│   ├── hooks/              # use-current-user, use-datasets, use-queries, …
│   ├── store/              # zustand — UI + dashboard edit state
│   └── lib/api.ts          # typed API client (single fetch surface)
│
├── docker/                 # compose + Dockerfiles
├── packages/shared-types/  # (placeholder)
├── .github/workflows/      # insights-cron, keepalive, test, deploy
└── datasets/               # sample CSVs for testing
```

---

## Aesthetic

The frontend uses an **editorial** design system — Fraunces serif + Hanken
Grotesk sans + IBM Plex Mono on cream paper (`#FAF7F2`) and ink (`#0A0A0A`),
with a single vermillion (`#D2391E`) accent. Sharp corners, 1-px rules, paper
grain texture, drop caps, masthead nav. Inspired by Wallpaper magazine and the
Bloomberg Terminal — designed to NOT look AI-generated.

Defined in:
- `apps/frontend/app/globals.css` — palette, utility classes (`.eyebrow`, `.dropcap`, `.rule`, `.link`, `.grain`)
- `apps/frontend/tailwind.config.ts` — fonts, colours, animations
- `apps/frontend/app/layout.tsx` — font loading (Fraunces with `opsz`/`SOFT`/`WONK` axes)

---

## Deployment

This repo defaults to **Profile B (bootstrap, $0/mo, no-CC)**:
Vercel Hobby + Render Free + Neon + Upstash + Cloudflare R2 + Gemini AI Studio.

Switch to **Profile A (production)** by flipping env vars in `.env` —
see §2.6 of `MASTER_IMPLEMENTATION_DIRECTIVE.md` or [DEPLOY.md](./DEPLOY.md) §6.

---

## Status

| Phase | Status |
|---|---|
| 0 — Scaffold | ✅ |
| 1 — Auth (email + Google OAuth) | ✅ |
| 2 — Ingestion + cleaning + EDA + metrics | ✅ |
| 3 — AI engine (Gemini Flash on Profile B) | ✅ |
| 4 — Dashboard builder | ✅ |
| 5 — PDF reports | ✅ |
| 5B — Insights agent + MCP server | ✅ |
| 6 — Billing | ⛔ Skipped on Profile B (per design) |
| 7 — Tests (auth, sqlparse fuzz, cleaning) | ✅ Coverage TBD |
| 8 — Deploy | 📘 [Guide ready](./DEPLOY.md)    |
