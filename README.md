# InsightFlow

[![CI](https://github.com/DeepRajak/insightflow-ai/actions/workflows/test.yml/badge.svg)](https://github.com/DeepRajak/insightflow-ai/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-black.svg)](./LICENSE)

**The analyst that shows its receipts.** Upload a spreadsheet of sales, orders or costs. InsightFlow finds the
week or month that moved, shows which product or region it sits in, runs checks that could prove it wrong, and
links each figure to the query behind it.

![The landing page: black columns for each week of sales, the last one marked in red](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/landing-2.jpg)

**[Open the live site](https://insightflowai.vercel.app/)** and press **Open the demo**: no account needed (the free server can take a minute to wake up). Or watch a first visit,
from the finding to the query behind it:

![A short film: the Brief says revenue fell 12.6%, the investigation opens, its checks, where the change sits, and the SQL behind the first figure](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/demo.gif)

| | |
|---|---|
| [What it does](#what-it-does) | [How often is it right?](#how-often-is-it-right) Measured, with the misses |
| [Three hard problems](#three-hard-problems) | [Run it](#run-it) without Docker, cloud accounts or an AI key |
| [Architecture](./docs/ARCHITECTURE.md) | [What is still weak](./docs/REVIEW.md) and [what comes next](./docs/ROADMAP.md) |

---

## What it does

The pictures show a made-up shop.

### 1. It finds the change

Each load is compared with the ones before. A move outside the usual range goes on the Brief, the front page, with
the query that found it.

![The Brief: revenue fell 12.6% in the week of 14 December, from 28,897 to 25,268](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/brief.jpg)

### 2. It works out where it sits

Every region, product and pair of them is held against its own past, and the one furthest from its usual line is
named. The more there are, the further it has to be, because among 200 places one is always odd by luck. It says "accounts for", never "caused": the data shows
where, not why.

![The change split by region, then by product inside West, with Trail Pack marked in red](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/where.jpg)

### 3. It tries to prove itself wrong

Is the period finished? Is data missing? Is it one large order? Is it inside normal movement? Would another analyst,
making other reasonable choices, get the same answer?

![Eight checks and what each one found: seven clean, one it could not tell](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/checks.jpg)

### 4. It shows the receipt

Each figure links to its query and the rows that came back. Anyone can run it again, or change it. Later, someone
writes down what it turned out to be, and the next investigation of the same place shows it.

![The receipts: the SQL behind the first figure beside its result](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/receipts.jpg)

### Around that

| Check a report before you send it: two figures here are wrong | Ask in plain English |
|---|---|
| ![A report with two wrong figures marked](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/report-check.jpg) | ![An answer in a sentence with a line chart of four regions](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/ask-chart.jpg) |
| **Goals, with a forecast tested on past months** | **Dashboards you can share by link** |
| ![Two goals, one behind and one on track](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/goals.jpg) | ![A dashboard with four figures and a weekly line](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/dashboard.jpg) |

It works on a phone too:

![Four phone screens: an investigation, a question, a goal and a dashboard](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/phone.jpg)

There are also roles and an activity log, the Brief by email, Slack or webhook, shared links that end after 30 days by
default, and an [MCP](https://modelcontextprotocol.io) server for Claude, Cursor and other clients. It reads CSV, Excel
and Parquet files, Postgres, MySQL, and web addresses.

---

## How often is it right?

The engine was measured on 1 January 2027, the parts that use AI on 24 December 2026, on made-up shops where the truth
is known. The page at [`/accuracy`](https://insightflowai.vercel.app/accuracy) shows the same figures and lets anyone hide a
change and watch the engine look for it.

| Test | Result |
|---|---|
| Hidden changes worth 5% of sales or more, named exactly | 334 of 366 |
| The same changes, found by sorting everything by the size of its change | 259 of 366 |
| All hidden changes, including very small ones, named exactly | 608 of 864 |
| Hidden changes where it blamed something else | 27 of 864 |
| Shops with nothing hidden where it still reported something | 11 of 480 |
| Findings stamped “Checks passed” that were exactly right | 608 of 645 |
| Plain-language questions, 8 of them unanswerable (Gemini 3.5 Flash-Lite) | 39 of 40 |
| Wrong figures caught in short test reports, with 64 of 64 right ones confirmed | 64 of 64 |

![The accuracy page: how often a hidden change was named exactly, by its size](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/accuracy-2.jpg)

**On real data.** It was given 73,004 rows of train rides from the City of Chicago, with no hints. It found the week in May
2013 when rides at nine stations fell to zero, and the station where they rose almost fivefold. A line had closed for
repairs. [Read the investigation](https://insightflowai.vercel.app/example/chicago).

![The investigation of Chicago's trains: rides fell to zero in 9 stations in the week of 20 May 2013](https://cdn.jsdelivr.net/gh/DeepRajak/insightflow-ai@main/docs/images/chicago.jpg)

What these do not show: the shops are one kind of made-up table, the tool and the test were built together, and the
report sentences were also used to fix the checker before it ran again on new shops. One real dataset is an example, not a
proof.
To repeat it, from `apps/backend`: `python scripts/measure_accuracy.py all`.

---

## Three hard problems

**A language model is a poor place to do arithmetic.** So it does not find the change. Fixed code writes the SQL,
DuckDB runs it, and the same file gives the same finding every time, with or without an AI key. The model may add up
to two sentences, which are marked. A sentence is dropped when a figure in it cannot be found in the results.

**Checking a report must not lead the witness.** Ask a model "is 12.6% right?" and it tends to agree. So every
figure is blanked out first. The model sees only the sentence with a gap and writes a query for the gap. Code runs
it and compares the result with what the report says.

**SQL written by a model, or by a visitor, runs on a server with 512 MB.** Each query must be
a single read-only statement, and the connection holds one table. DuckDB runs with file and network access switched
off, a memory limit and a time limit. That was not enough: one expression can build a text of gigabytes before the limit
notices. So the functions that can do that weigh the result before they make it.
Columns that look like names, emails or phone numbers are replaced with stand-ins in the copy the model works on.

---

## Run it

You need Python 3.12 and Node 22.

```powershell
cd apps/backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe scripts/run_local.py      # API on :8000, SQLite and a local folder
```

```powershell
cd apps/frontend
npm ci
npm run dev:local                                  # site on :3000, talks to the local API
```

The commands are for PowerShell. On macOS or Linux, use `.venv/bin/python` in place of `.venv/Scripts/python.exe`.

Press **Open the demo**, or create an account and choose **Try a sample shop**. Only the AI and Google sign-in keys are read from `.env`, and both
are optional: investigations run without an AI key and are written by rule.

### Tests

```powershell
cd apps/backend; .venv/Scripts/python.exe -m pytest -q
```

They use SQLite, so they need no service. GitHub also runs the migrations and the tests of the API on Postgres, which the live
site uses. Set `TEST_POSTGRES_URL` to do the same on an empty database of your own: everything in it is deleted.

The browser test makes a first visit, from sign-up to a shared dashboard. It needs Chrome, and no keys:

```powershell
cd apps/backend; .venv/Scripts/python.exe scripts/run_local.py   # one window
cd apps/frontend; npm run build:local; npm run start:local       # another
cd apps/frontend; npm run test:browser                           # a third
```

### With Docker

```powershell
Copy-Item .env.example .env      # then set JWT_SECRET_KEY, ENCRYPTION_KEY and, for the AI parts, GOOGLE_GEMINI_API_KEY
Copy-Item apps/frontend/.env.local.example apps/frontend/.env.local   # replaces the one you may have
docker compose up -d
docker compose exec backend alembic upgrade head
```

The site is on `localhost:3000`, the API on `localhost:8000` with its reference at `/docs`.

---

## How it is built

```mermaid
flowchart LR
  person([Person]) --> site[Next.js site]
  agent([AI assistant]) -- MCP --> api
  site --> api[FastAPI, one process]
  api --> pg[(Postgres<br/>accounts, results)]
  api --> files[(File storage<br/>one Parquet file per load)]
  files --> duck[DuckDB, locked<br/>does all arithmetic]
  duck --> engine[Investigation engine<br/>fixed code]
  engine --> api
  api -. question, private values hidden .-> llm[Gemini]
  llm -. SQL and sentences .-> check{SQL and<br/>figure checks}
  check --> duck
```

| | |
|---|---|
| Site | Next.js 15, React 19, Tailwind, TanStack Query, plain three.js for the 3D columns |
| API | FastAPI, SQLAlchemy 2 (async), Pydantic 2, Alembic |
| Data | DuckDB and Polars on one cleaned Parquet file per dataset; Postgres for everything else |
| AI | Gemini, behind one small interface, with a daily budget per workspace and a rule-based answer when it is out |
| Hosting | Vercel, Render, Neon, Upstash and S3-compatible storage, all on free plans |

```
apps/
  backend/             the API: app/ (code), tests/, scripts/ (run locally, measure accuracy)
  frontend/            the site: app/ (pages), components/, hooks/, lib/, tests/ (a first visit in a browser)
docs/                  architecture, deployment, design rules, review, roadmap
.claude/skills/        how to make the common changes here, for people and for Claude Code
.github/workflows/     tests on every change
docker-compose.yml     the whole stack on one machine
render.yaml            settings of the API server
```

How the parts work together, and why they were chosen, is in the [architecture](./docs/ARCHITECTURE.md).

## Documents

| | |
|---|---|
| [Architecture](./docs/ARCHITECTURE.md) | The parts, what happens to a file and to a question, the tables, security, the decisions |
| [Deployment](./docs/DEPLOYMENT.md) | Putting it online on free plans, step by step |
| [Design rules](./docs/DESIGN.md) | Type, colour, words and motion |
| [Review](./docs/REVIEW.md) | A critical look at every page, and what is still weak |
| [Roadmap](./docs/ROADMAP.md) | What was decided, what is done, what comes next |
| [Contributing](./CONTRIBUTING.md), [Security](./SECURITY.md) | How to change it, and how to report a hole |

---

## Who made it

Designed and built by Deep Rajak. MIT licence.
