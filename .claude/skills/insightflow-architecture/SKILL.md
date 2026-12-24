---
name: insightflow-architecture
description: Project orientation for InsightFlow AI. Loads when starting any non-trivial task that touches multiple files, when the user asks "where does X live", when you're unsure which folder a new file belongs in, or when a change could affect memory, the AI quota, private data or background work on the free server. Reference for the stack, deployment, folder layout, and "how we do things here" conventions.
---

# InsightFlow AI: where things are and how we work

InsightFlow is the analyst that shows its receipts: it finds what changed in someone's data, tests the finding, and links
every figure to its query. How the parts work together: `docs/ARCHITECTURE.md`. Direction: `docs/ROADMAP.md`. State of every page, with what is weak: `docs/REVIEW.md`.

**It runs on free hosting, and that shapes the code.** One process with 512 MB and a tenth of a processor, which sleeps when
nobody uses it. 15 AI calls a minute to each model, for everybody together.

## Stack

| Layer | What | Notes |
|---|---|---|
| Frontend | Next.js 15 (App Router), React 19, Tailwind, TanStack Query | On Vercel. Three pieces come from shadcn/ui (`components/ui`: dialog, dropdown menu, sonner). Look and words: `docs/DESIGN.md` |
| Type and colour | Special Gothic in two widths, ink on paper `#FAF7F2`, one red `#D2391E` | Red means "this changed" and nothing else |
| Charts and 3D | Recharts, own HTML and SVG, three.js used directly | No Plotly, no Monaco, no animation library, no React Three Fiber |
| Backend | FastAPI (Python 3.12), SQLAlchemy 2 async, Pydantic v2 | On Render, one process |
| Database | Neon Postgres, Alembic migrations 0001 to 0009 | Migrations use the address without `-pooler`. `pgvector` is there for old migrations only |
| Data | Polars reads and cleans, DuckDB answers | No pandas. The cleaned rows are saved once per load (`Dataset.clean_path`), and everything reads that copy |
| Files | Cloudflare R2 through boto3 | `STORAGE_BACKEND=local` for development and tests |
| AI | Gemini over plain HTTP. Claude if `ANTHROPIC_API_KEY` is set and a provider setting says `claude` | Names in `GEMINI_MODEL` and `GEMINI_FALLBACK_MODEL`. Google retires models often, so never write one into code |
| Redis | Upstash, optional | Keeps used and ended refresh tokens and the count of AI calls for the day. Everything works without it. Rate limits do not use it |
| Background work | FastAPI `BackgroundTasks`, in the same process | There is no Celery and no worker |
| Schedule | None set up now. A scheduler would send a signed POST to `/api/internal/cron/*` | Only mounted when `SCHEDULER_MODE=github_actions` |
| Sign-in | Own tokens (15 minutes, and 7 days to renew), Google | Google uses a pop-up that returns a code, so the API needs `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` |
| Email | Resend | Password resets and deliveries. Without it the site says so |

## Folders

```
apps/backend/app/
  api/              One file per resource, thin. router.py mounts them. common.py: ready_dataset, in_utc
  models/ schemas/  Tables, and request and response models that several files share
  services/         The work. No routes here. A few files raise HTTPException, new ones raise their own errors
    pipeline.py       Load a dataset and work out everything we store about it
    etl_service.py, file_limits.py, cleaning_service.py, eda_service.py   read, check the size, clean, describe
    query_service.py  DuckDB, the saved copy, the cache of open datasets
    profile.py, kpi_service.py, metrics_service.py   what is in it, key figures, definitions
    insights_service.py, anomaly.py, data_guard.py, goal_service.py   what changed, what looks wrong, pace
    investigation/    engine, alternatives (the same change worked out other ways), story, service
    documents/        reader (PDF, Word, slides), checker (blank, query, compare), service
    evidence.py       Are the figures in this sentence in this result?
    privacy.py        What a model may see. Everything sent to one goes through here
    ai/               router (failover), budget (limits), prompts, service, wording (sentences by rule),
                      answer_cache (same question, word for word), periods (dates in an answer),
                      belongs (is each figure said of the right thing), sql_safety, the providers
    connectors/       postgres, mysql, rest_api, and what they share: errors, frames, newest
    brief_service.py, dashboard_service.py, share_service.py, delivery_service.py, pdf_service.py, mcp_tools.py
    account_service.py, auth_service.py, google_auth.py, team_service.py, audit.py
    recovery.py       Closes work that a restart cut off
    sample_data.py, planted.py   the sample shop, and shops with a hidden change for the accuracy test
  workers/          eda_worker (a dataset), report_worker (a PDF), insights_worker (a schedule)
  middleware/       edge.py (size of requests, headers), rate_limit.py
  utils/            heavy, lane, net (address checks), security (passwords), jwt, token_blocklist, encryption, text
  templates/        The PDFs
  database/         session.py, migrations/versions
apps/backend/scripts/   run_local, measure_accuracy (writes lib/accuracy.json), build_example (writes the /example data)

apps/frontend/
  middleware.ts     Which addresses need an account
  app/page.tsx, app/example, app/accuracy        public pages
  app/(auth)        sign in, sign up, forgotten password
  app/(app)         the product: dashboard (the Brief), ask, investigations, documents, goals, datasets, dashboards,
                    settings (account, team, delivery, activity, assistants)
  app/d, app/s, app/invite    shared dashboards, shared investigations, invites
  components/       one folder per area, plus shared/ (buttons, forms, errors), motion/, three/, charts/, ui/
  hooks/            every query and change. poll.ts: how to wait for the server
  lib/api.ts        the only place that calls the API. lib/site.ts: addresses of the site, the code and the author
```

## Rules that are easy to break

1. **SQL does the arithmetic, the model writes the sentences.** A figure that is not in the result is left out or replaced.
   The trust grade comes from checks, never from the model. When a model is asked for a change, ask for the two levels and
   subtract in code.
2. **Say "accounts for", never that one thing brought about another.** The data shows where a change sits, not why.
3. **Nothing reaches a model except through `services/privacy.py`.** Private values live in a separate copy with stand-ins.
   A column nobody has looked at counts as private.
4. **Every AI call goes through `complete_with_failover`,** which counts it: 200 a day for a workspace, 1,000 for the app.
   Everything must still work when no model answers.
5. **Every query from a person or a model goes through `query_service`,** which runs `sql_safety`. DuckDB has no files, no
   network and no settings.
6. **Memory is the tightest limit.** Loading a whole dataset happens inside `async with heavy_work():`, one at a time in the
   whole app. Never nest it: the inner one waits for ever. Let go of a frame as soon as you can.
7. **Long jobs wait in a `Lane`:** investigations, document checks and PDFs, one at a time each, with a limit per workspace.
   Their rows must be closed by `recovery.py` after a restart. A dataset load is taken with `eda_worker.claim` first.
8. **Nothing blocking on the event loop.** It stops everyone. Use `asyncio.to_thread`.
9. **Every route is tied to a workspace and a role.** `get_current_workspace` lets a viewer read and asks for an editor on
   every other method. `get_workspace_to_ask` and `require_admin` are the exceptions. `X-Workspace-Id` picks the workspace.
   The database has no row-level security.
10. **Read only the columns you show.** Lists must not load stored results. Database traffic is limited too.
11. **What people see is a sentence** that says what happened and what to do. Driver errors, addresses and keys never reach
    a page or a log. Connection settings are stored encrypted (`dataset.connection["_encrypted"]`).
12. **Anything someone could ask about later** goes in the log with `audit.record(...)`, before the commit.

After changing the engine, a prompt or a model, run `scripts/measure_accuracy.py`. The top of the file lists its parts: `engine`
needs no AI, `questions` and `documents` call a real model, `publish` writes the page.

## Run and test, without any cloud service

```powershell
cd apps/backend;  .venv/Scripts/python.exe scripts/run_local.py          # API on :8000, SQLite, a local folder
cd apps/frontend; npm run dev:local                                      # the site, using that API
cd apps/backend;  .venv/Scripts/python.exe -m pytest -n 2; ruff check app tests scripts
cd apps/frontend; npm run typecheck; npm run lint
```

**The `.env` files in this project point at live services.** Do not start the app with them for a test, do not run Alembic
with them, and never print them.

## Other skills

- New route: **add-api-endpoint**
- New page or section: **add-frontend-page**
- New chart: **add-chart-type**
- New data source: **add-connector**
- A dataset does not finish loading: **debug-eda-failure**
