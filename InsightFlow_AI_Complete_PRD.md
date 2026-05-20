# InsightFlow AI — Complete Product Requirements Document
### AI-Powered Data Analytics Platform
**Version:** 3.0 (Build-Ready — 2026 enhancements integrated)
**Date:** May 2026
**Status:** Build-Ready — engineering may begin Phase 0 against this spec

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Problem Statement](#2-problem-statement)
3. [Product Vision & Goals](#3-product-vision--goals)
4. [Target Users & Personas](#4-target-users--personas)
5. [Competitive Landscape](#5-competitive-landscape)
6. [Feature Scope — Phases 1 through 6](#6-feature-scope--phases-1-through-6)
7. [Functional Requirements](#7-functional-requirements)
8. [Non-Functional Requirements](#8-non-functional-requirements)
9. [System Architecture](#9-system-architecture)
10. [Tech Stack — Full Breakdown](#10-tech-stack--full-breakdown)
11. [Database Schema](#11-database-schema)
12. [Project Folder Structure](#12-project-folder-structure)
13. [Data Flow & AI Pipeline](#13-data-flow--ai-pipeline)
14. [UI/UX Design Principles](#14-uiux-design-principles)
15. [API Design Overview](#15-api-design-overview)
16. [Pricing & Monetization](#16-pricing--monetization)
17. [Security & Compliance](#17-security--compliance)
18. [Week-by-Week Build Order](#18-week-by-week-build-order)
19. [Risks & Mitigations](#19-risks--mitigations)
20. [Success Metrics](#20-success-metrics)
21. [Portfolio & Resume Value](#21-portfolio--resume-value)
22. [Advanced Features (Post-MVP)](#22-advanced-features-post-mvp)
23. [Open Questions](#23-open-questions)

---

## 1. Executive Summary

**InsightFlow AI** is a cloud-based SaaS platform that makes data analytics accessible to everyone — technical and non-technical users alike. Users connect any data source, receive instant automated analysis, build interactive dashboards, and query their data through a conversational AI interface powered by best-of-breed LLMs (Anthropic Claude for SQL/tool-use, Google Gemini for long-context summarization).

The platform eliminates the barrier between raw data and real business insights by combining:
- An **ETL pipeline** that ingests, cleans (Polars + Pandas), and stores data automatically
- A **lightweight semantic / metric layer** that lifts NL→SQL accuracy from ~40% (raw schema) to ~83% (governed metrics) — the single biggest accuracy unlock in 2026 BI tooling
- A **multi-provider AI analytics engine** (Claude Sonnet for SQL/tool-use, Gemini Flash/Pro for summaries) with prompt caching and a pgvector-backed query-embedding cache
- A **natural language interface** that converts plain English to SQL and charts via schema- and metric-injected prompts
- A **proactive Insights Agent** that runs scheduled anomaly detection and pushes plain-English findings (Slack / email) — no need to ask
- An **MCP (Model Context Protocol) server** so external agents (Claude Desktop, Cursor, custom apps) can query InsightFlow workspaces as a tool
- A **drag-and-drop dashboard builder** for business reporting
- A **PDF report generator** for executive-level output

**Core Value Proposition:**
> *"Connect your data, ask a question, get an insight — no SQL, no code, no waiting. Or let the agent surface the insight before you ask."*

**Business Model:** Cloud SaaS, Freemium (Free + Pro + Business tiers) with usage-based AI add-on, Stripe-powered billing.

---

## 2. Problem Statement

### For Non-Technical Users (Managers, Founders, Analysts)
- BI tools like Tableau or Power BI require SQL knowledge and dedicated training
- Getting answers takes days of back-and-forth with data teams
- Dashboards are hard to build; insights go stale before they reach decision-makers
- No way to ask spontaneous, freeform questions about live data

### For Technical Users (Data Analysts, Data Scientists)
- Repetitive EDA (Exploratory Data Analysis) wastes hours on every new dataset
- Data cleaning is manual and error-prone — missing values, wrong types, duplicates
- Fragmenting between Jupyter, SQL clients, and dashboarding tools breaks workflow
- Sharing findings with non-technical stakeholders requires rebuilding dashboards elsewhere

### The Market Gap
Most existing tools are either too simple (Julius AI, Polymer — CSV only), too expensive (Domo at $300/user/month, Tableau at $75/month), or not AI-native (Power BI Copilot is bolted on top). InsightFlow AI is built AI-first, data-first, and priced for the modern market.

---

## 3. Product Vision & Goals

### Vision
To be the go-to AI-powered analytics platform for teams and individuals who need to understand their data fast — without becoming data engineers.

### MVP Goals (Month 0–5)

| Goal | Status |
|---|---|
| CSV/Excel upload with auto-cleaning (Polars-fast) | ✅ MVP |
| PostgreSQL, MySQL, Snowflake, BigQuery connectors | ✅ MVP |
| REST API connector | ✅ MVP |
| S3 + Google Drive connectors | ✅ MVP |
| Automated EDA + AI summary on upload | ✅ MVP |
| Auto data cleaning (nulls, types, duplicates, outlier flags) | ✅ MVP |
| KPI generation (sales, customers, operations) | ✅ MVP |
| **Semantic / metric layer (YAML-defined dimensions + measures)** | ✅ MVP |
| Manual SQL Query Engine (Monaco + AST allowlist validation) | ✅ MVP |
| **Multi-provider NL AI chat (Claude Sonnet + Gemini, routed)** | ✅ MVP |
| **Prompt cache + pgvector query-embedding cache** | ✅ MVP |
| Interactive chart builder (8 chart types) | ✅ MVP |
| Drag-and-drop dashboard builder | ✅ MVP |
| PDF report export with AI executive summary | ✅ MVP |
| **Scheduled Insights Agent (anomaly + trend push)** | ✅ MVP |
| **MCP server endpoint (external agents query workspaces)** | ✅ MVP |
| **Public demo mode (preloaded datasets, no signup)** | ✅ MVP |
| User auth, workspaces, sharing | ✅ MVP |
| Freemium + usage-based billing via Stripe | ✅ MVP |

### Scale Goals (Month 6–18)
- Multi-user team collaboration with comments and @-mentions
- Investigation chains (multi-step agentic root-cause analysis)
- Dashboard embedding SDK for third-party apps
- Real-time streaming data (Kafka / WebSocket)
- MotherDuck integration for cloud-scale DuckDB workloads
- SOC 2 Type II compliance
- Open Semantic Interchange (OSI) import — load existing dbt/Cube/MetricFlow definitions
- Apache Airflow for scheduled pipeline orchestration

---

## 4. Target Users & Personas

### Persona 1 — Priya, Business Manager (Non-Technical)
- **Role:** Growth Manager at a 50-person SaaS startup
- **Pain:** Waits 3 days for a data analyst to answer "Which campaign had the highest conversion?"
- **Needs:** Ask a question in plain English, get a chart immediately, share it with the team
- **Tech level:** Excel-comfortable, not SQL-fluent

### Persona 2 — Arjun, Data Analyst (Technical)
- **Role:** Analyst at a mid-sized e-commerce company
- **Pain:** Spends 60% of time on repetitive EDA, data cleaning, and dashboard creation
- **Needs:** Upload a dataset, auto-profile and clean it, build charts fast, write SQL when needed
- **Tech level:** Writes SQL and Python daily; wants to move faster

### Persona 3 — Meera, Startup Founder (Semi-Technical)
- **Role:** CTO/Co-founder of an early-stage startup
- **Pain:** No dedicated data team; needs product metrics and financial KPIs in one place
- **Needs:** Connect their PostgreSQL production DB, see a live dashboard, share it with investors as a PDF
- **Tech level:** Can read SQL, not an analytics expert

---

## 5. Competitive Landscape

| Platform | NL Queries | Semantic Layer | Multi-Model | MCP Server | Agentic Insights | Auto-Clean | Sources | Price/user |
|---|---|---|---|---|---|---|---|---|
| **InsightFlow AI** | ✅ Claude+Gemini | ✅ YAML metrics | ✅ Routed | ✅ Native | ✅ Scheduled | ✅ | CSV, DB, Warehouse, API, Cloud | Free + $19–49/mo + usage |
| Tableau | Partial (Pulse) | Partial | ❌ | ❌ | Partial | ❌ | 200+ | $75/mo |
| Power BI | Copilot (add-on) | ❌ | ❌ | ❌ | ❌ | ❌ | MS ecosystem | $10–30/mo |
| ThoughtSpot | ✅ Sage | ✅ | Partial | ❌ | Partial | ❌ | Enterprise DBs | $$$$ |
| Julius AI | ✅ | ❌ | ✅ | ❌ | ❌ | Partial | CSV only | $20–50/mo |
| Polymer | Basic | ❌ | ❌ | ❌ | ❌ | ❌ | CSV only | $20/mo |
| Domo | ✅ | ✅ | ❌ | ❌ | Partial | Partial | Extensive | $300/mo |
| Metabase | Partial | Partial | ❌ | ❌ | ❌ | ❌ | DBs | Free / self-hosted |
| Cube + LLM | Via API | ✅ Native | Bring-your-own | ✅ | ❌ | ❌ | Warehouse | Self-host / Cloud |

**InsightFlow AI differentiators (2026):**
1. **Semantic layer in the MVP** — most competitors at this price point send raw schema to the model, accepting ~40% NL→SQL accuracy. We ship governed metrics from day one (~83% accuracy benchmark).
2. **Multi-provider model routing** — Claude Sonnet 4.6 for SQL/tool-use accuracy, Gemini Pro for 1M-token document/dashboard summarization, automatic failover. Most rivals are single-model.
3. **MCP server** — InsightFlow is itself a tool any agent can use. Distribution multiplier no other low-cost BI tool has.
4. **Proactive Insights Agent** — pushes anomalies and trends without being asked (Gartner 2026: "agentic analytics shift from pull to push").
5. **AST-based SQL safety** — `sqlparse` allowlist, not keyword regex; resistant to comment-injection and quoted-identifier bypasses.
6. **Prompt + query-embedding cache** — pgvector retrieval of similar past answers cuts hallucinations *and* token cost ~70%.
7. **Auto data cleaning + EDA + AI summary in under 30 seconds** — Polars-accelerated cleaning pipeline.
8. **Manual SQL engine alongside AI chat** — serves both technical and non-technical users.
9. **PDF report export** — takes insights to boardrooms.
10. **Public demo, no signup** — preloaded datasets converting top-of-funnel without friction.
11. **Freemium + usage-based** — lowest entry price with metered overage (matches how LLM APIs bill).

---

## 6. Feature Scope — Phases 1 through 6

Phase-to-week mapping (see §18 for the full schedule): P1 → W1–W2, P2 → W3–W4, P3 → W5–W6, P4 → W7, P5 → W8, P6 → W9, polish/test/launch → W10.

### Phase 1 — Core Analytics Platform (Weeks 1–2)

**User Authentication**
- Sign up with email + password, or Google OAuth (via NextAuth.js)
- JWT sessions with refresh token rotation
- Protected dashboard routes

**Dataset Upload & Management**
- Upload CSV and Excel files (up to 100MB on Free, 1GB on Paid)
- View all datasets, rename, delete, view schema
- Data preview: first 100 rows in TanStack Table

**Upload Pipeline:**
```
Upload File → Validate (type, size) → Pandas Cleaning
→ Schema Inference → Create/Insert into PostgreSQL table → Store metadata
```

**Auto Data Cleaning**
Automatically handles on every upload:
- Missing values → fill with median (numeric) or mode (categorical), or flag for user
- Duplicate rows → detect and remove with user confirmation
- Incorrect data types → infer correct types (date strings → datetime, numeric strings → float)
- Null detection → report null % per column with visual warning

Libraries: Pandas + NumPy

**Dataset Schema View**
- Column names, inferred types, null %, unique values
- Metadata editor: rename columns, override types, mark primary key

---

### Phase 2 — Analytics Engine + Semantic Layer (Weeks 3–4)

**Auto EDA (Exploratory Data Analysis)**
On upload/connection, auto-run within 30 seconds:
- Row + column count
- Per-column: null %, unique count, min/max/mean/std/percentiles (numeric), top values (categorical)
- Distribution histograms (sampled)
- Correlation matrix for numeric columns
- Outlier detection flags
- AI-generated plain-English summary (via Gemini)

**KPI Generation**
System auto-detects and generates relevant KPIs based on data type:
- Sales data: Total Revenue, Avg Order Value, Month-over-Month Growth, Top Products
- Customer data: Retention Rate, Churn Rate, CLV, New vs Returning
- Operations: Avg Processing Time, Error Rate, Throughput
KPI cards displayed as a summary panel above charts.

**Auto Visualization Generator**
Automatically detects column types and generates appropriate charts:
- Numeric columns → Histogram, Box plot
- Categorical + Numeric → Bar chart, Pie chart
- Two Numeric columns → Scatter plot
- Date + Numeric → Line chart (time series)
- Correlation matrix → Heatmap

Chart types supported: Bar, Line, Pie, Scatter, Heatmap, Histogram, Area, Box

**Manual SQL Query Engine**
Technical users can write and run raw SQL against their dataset:
```sql
SELECT category, SUM(sales) AS total_sales
FROM orders
GROUP BY category
ORDER BY total_sales DESC;
```
- Results displayed in TanStack Table
- Run query, see results, pin to dashboard
- Query history saved per dataset

---

### Phase 3 — AI Layer (Weeks 5–6)

**AI Chat With Data (Main Feature)**
Users ask natural language questions:
- "What are the top-selling products?"
- "Why did sales drop in March?"
- "Show revenue trend by region."

**Semantic / Metric Layer (lifts NL→SQL from ~40% → ~83% accuracy)**
Each dataset has an auto-generated `metrics.yml` the user can edit:
```yaml
dataset: orders
dimensions:
  - name: region
    column: region
    type: categorical
  - name: order_date
    column: order_date
    type: time
    grain: day
measures:
  - name: revenue
    expression: SUM(amount)
    format: currency
  - name: aov
    expression: SUM(amount) / COUNT(DISTINCT order_id)
    description: average order value
joins: []                 # multi-dataset joins (post-MVP)
```
The metric layer is injected into every NL→SQL prompt (alongside schema + sample rows). When the user asks "top regions by revenue", the model emits `SELECT region, SUM(amount) FROM data GROUP BY region` — bound to *governed metric definitions*, not free-form column guesses.

**Multi-Provider AI Workflow (with caching)**
```
User Question
      ↓
1. Embedding Cache Lookup (pgvector)
   - Embed question → cosine search past queries (this user / this dataset)
   - If similarity > 0.92 AND result < 1hr old → return cached result, skip LLM
      ↓
2. Context Builder
   - schema + 5 sample rows + metric YAML + last 3 conversation turns
   - Anthropic prompt cache: schema + metrics block marked cacheable
     (90% token discount on cache hits)
      ↓
3. Model Router
   - SQL generation / tool-use      → Claude Sonnet 4.6 (highest SQL accuracy)
   - Summaries / long-context       → Gemini Pro (1M context)
   - Simple aggregations             → Gemini Flash (cheap + fast)
   - Failover order: Claude → Gemini → Flash
      ↓
4. Structured-output call (JSON schema enforced)
   Returns: {sql, chart_type, chart_config, insight, followups, confidence}
      ↓
5. SQL Safety Validator (sqlparse AST, see §17)
   - Allowlist: SELECT, WITH, CTE
   - Block: DROP, DELETE, UPDATE, INSERT, CREATE, ALTER, ATTACH, COPY
   - Enforce LIMIT 1000 if absent
      ↓
6. Execute via DuckDB (files) or connector (DBs/warehouses)
      ↓
7. Stream chart + insight to UI; persist to queries table + embedding cache
      ↓
8. Suggested follow-up questions (3, generated alongside)
```

**Natural Language to SQL**
User types: "Show top 5 customers by revenue"
Router picks Claude Sonnet, metric layer resolves `revenue` to `SUM(amount)`:
```sql
SELECT customer_name, SUM(amount) AS revenue
FROM data
GROUP BY customer_name
ORDER BY revenue DESC
LIMIT 5;
```

**AI Features**
- NL-to-SQL with **semantic + schema + sample-row context**
- NL-to-Chart: provider emits Recharts/Plotly config JSON (structured output)
- AI Insight Cards: auto-generated business commentary
  - "Sales dropped 22% in March mainly due to decline in the electronics category."
  - "Your top customer accounts for 34% of total revenue — high concentration risk."
- **Confidence score** returned with every answer; low-confidence answers show a "verify" badge and the generated SQL prominently
- Suggested follow-up questions after each response
- Conversation history maintained per dataset
- Query refinement: "Make it a bar chart", "Filter to Q3 only"
- **Prompt caching** (Anthropic + Gemini both supported) on the static schema/metrics block
- **pgvector query-embedding cache** — recurring questions return without re-billing the LLM

---

### Phase 4 — Dashboard Builder (Week 7)

**Drag-and-Drop Dashboard Canvas**
- Grid-based canvas (dnd-kit)
- Widget types: Charts, KPI cards, Text blocks, Filters, Date range pickers
- Drag charts from AI chat history directly onto dashboard
- Save, name, and load dashboards
- Responsive layout (desktop + tablet)

**Dashboard Features**
- Filters: dropdown, date range, search
- Drill-down: click a bar to filter all charts on the page
- Multi-dataset dashboards (paid tier)
- Share via public link or invite-only link

---

### Phase 5 — Report Generator + Billing (Week 8)

**PDF Report Generator**
Generate professional export containing:
- Dashboard screenshot (all charts)
- KPI summary table
- AI-generated executive summary (2–3 paragraphs, Gemini-written)
- Individual chart images with captions
- Data table preview (first 20 rows)

Output: Downloadable PDF via WeasyPrint (Python) or Puppeteer (headless Chrome).

**Report Customization**
- Add company logo (paid tier)
- Choose which sections to include
- Auto-schedule report generation (paid tier)

---

### Phase 6 — Agentic Insights + MCP Server (Week 9)

This phase converts InsightFlow from a request/response BI tool into a **proactive, embeddable analytics agent**. Two distinct surfaces:

#### 6.1 Insights Agent (push, scheduled)

A Celery Beat-scheduled worker that runs **per dataset** at the user's chosen cadence (hourly / daily / weekly):

```
For each tracked numeric or time-series column:
  1. Pull last N days from DuckDB / connector
  2. Forecast next point (LLM-as-forecaster, à la SigLLM / LLMAD)
  3. Compare actual vs predicted; flag if |delta| > 2σ
  4. Run trend detection (Mann-Kendall) on rolling window
  5. Compose plain-English insight via Claude Sonnet
     ("Revenue in NE dropped 18% week-over-week — concentrated
      in SKU-4421 (stockout suspected)")
  6. Persist to insights table; push to user's chosen channel
     (in-app feed, email digest, Slack, webhook)
```

Each insight has:
- `severity` (info / warning / critical)
- `narrative` (the AI-written explanation)
- `evidence_sql` (the query that surfaced it)
- `suggested_action` (optional)
- `dismissed_at` (user can dismiss / snooze)

#### 6.2 MCP Server

Expose the InsightFlow query surface as a **Model Context Protocol** server so external agents (Claude Desktop, Cursor, custom apps) can use InsightFlow as a tool:

```
MCP tools exposed:
  - list_workspaces()
  - list_datasets(workspace_id)
  - get_dataset_schema(dataset_id)
  - get_dataset_metrics(dataset_id)         # the semantic layer
  - query_dataset(dataset_id, question)     # full NL→SQL→result
  - run_sql(dataset_id, sql)                # raw SQL (allowlist enforced)
  - get_insights(dataset_id, since)         # recent agent findings
  - get_kpis(dataset_id)
```

Transport: streamable HTTP (per 2026 MCP spec) at `https://api.insightflow.ai/mcp`. Auth via per-user API key issued from Settings. Rate-limited identically to the human API. Tasks primitive (async, per MCP 2026 roadmap) used for any operation > 5s.

A user can then ask Claude Desktop: *"Use my InsightFlow workspace to summarize last week's revenue anomalies and draft a paragraph for our investor update."* — and Claude orchestrates `get_insights` + `query_dataset` calls.

#### 6.3 Investigation Chains (post-MVP foundation)

Not full agentic loops in MVP, but the building blocks: when a user asks a "why" question ("why did sales drop?"), the AI service:
1. Issues the primary aggregate query
2. Identifies the dimension with the largest delta
3. Re-runs decomposed by that dimension
4. Composes a multi-paragraph answer with embedded charts

Limit: 3 sub-queries per top-level question. Full open-ended agentic exploration is a Phase 7+ feature.

#### Phase 6 deliverables
- `insights_worker.py` (Celery Beat schedule)
- `insights` table + REST endpoints (`GET /insights`, `POST /insights/{id}/dismiss`)
- In-app Insights Feed UI (left-rail badge with unread count)
- Email digest template (Resend)
- Slack webhook integration (optional per user)
- MCP server (`mcp` Python SDK, mounted under `/mcp`)
- API key management UI in Settings

---

## 7. Functional Requirements

### 7.1 Authentication & Authorization
- FR-01: Register with email + password, or Google OAuth
- FR-02: JWT sessions (15-minute access token, 7-day refresh token)
- FR-03: Role-based access: Owner, Editor, Viewer per workspace
- FR-04: Free tier: 1 workspace, 3 data sources, 50 AI queries/month

### 7.2 Data Ingestion & Cleaning
- FR-05: Upload CSV/Excel; auto-detect schema and data types
- FR-06: Auto data cleaning on upload (null handling, dedup, type coercion)
- FR-07: Database connector: PostgreSQL, MySQL (host, port, credentials)
- FR-08: REST API connector: URL, method, headers, auth token
- FR-09: S3 connector: bucket, path, AWS key/secret
- FR-10: Google Drive picker: OAuth-based file selector
- FR-11: Data preview (100 rows) in TanStack Table after connection
- FR-12: Metadata editor: rename columns, set types, mark primary key

### 7.3 EDA & Analytics
- FR-13: Auto-run EDA pipeline within 30 seconds of upload
- FR-14: EDA report: row/col count, null %, unique values, distributions, correlations, outliers
- FR-15: AI-generated plain-English dataset summary
- FR-16: KPI cards auto-generated based on detected data domain
- FR-17: Auto-generated starter charts (3–5) based on column types

### 7.4 SQL Query Engine
- FR-18: Monaco editor (VS Code-style) for writing SQL
- FR-19: Execute SQL against connected dataset (DuckDB for files, connector for DBs)
- FR-20: Results in TanStack Table with sort, filter, pagination
- FR-21: Save and name queries; query history
- FR-22: Pin query results as dashboard widgets

### 7.5 AI Query Interface
- FR-23: Chat panel with streaming AI responses (token-by-token)
- FR-24: Gemini converts NL → SQL → executes → returns chart config + insight text
- FR-25: User can refine ("Filter to North region", "Show as line chart")
- FR-26: Conversation history per dataset session
- FR-27: Suggested follow-up questions after each answer
- FR-28: Validate generated SQL before executing; show to user before running

### 7.6 Visualization & Dashboard
- FR-29: Chart types: bar, line, pie, scatter, heatmap, histogram, area, box
- FR-30: Chart builder: axis config, colors, labels, legend
- FR-31: Drag-and-drop dashboard canvas (dnd-kit)
- FR-32: Dashboard widgets: chart, KPI card, text, filter, date picker
- FR-33: Save, name, version dashboards
- FR-34: Share dashboard via public or private link
- FR-35: Export individual chart as PNG
- FR-36: Export full dashboard as PDF with AI executive summary

### 7.7 Billing
- FR-37: Stripe Checkout for plan upgrades
- FR-38: Usage meter visible in UI (queries used / monthly limit)
- FR-39: 3-day grace period when limits exceeded before access restriction
- FR-40: Stripe webhook handler for lifecycle events (paid, cancelled, failed)

---

## 8. Non-Functional Requirements

| Category | Requirement |
|---|---|
| Performance | AI query response < 5 seconds for datasets up to 500K rows |
| Performance | Dashboard load time < 2 seconds |
| Performance | EDA pipeline completes < 30 seconds |
| Scalability | Support 10,000 concurrent users at full scale |
| Availability | 99.9% uptime SLA (paid tiers) |
| Security | Data encrypted at rest (AES-256) and in transit (TLS 1.3) |
| Privacy | Full dataset never sent to Gemini — only schema + sample |
| Privacy | GDPR-compliant data deletion within 72 hours on request |
| Observability | Full request tracing, error monitoring, AI query logging |
| Reliability | Background jobs with retry logic (max 3 attempts, exponential backoff) |

---

## 9. System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                         CLIENT LAYER                            │
│           Next.js 15 (App Router) + React 19                   │
│   Tailwind CSS + shadcn/ui + Recharts/Plotly + TanStack Table  │
└─────────────────────┬───────────────────────────────────────────┘
                      │ HTTPS / WebSocket
┌─────────────────────▼───────────────────────────────────────────┐
│                       API GATEWAY LAYER                         │
│                    FastAPI (Python 3.12)                        │
│           Auth Middleware │ Rate Limiting │ CORS                │
└──────┬──────────┬─────────┬──────────────┬──────────────────────┘
       │          │         │              │
┌──────▼──┐ ┌────▼───┐ ┌───▼─────┐ ┌─────▼──────┐
│  Auth   │ │  ETL   │ │   AI    │ │ Dashboard  │
│ Service │ │Service │ │ Service │ │  Service   │
│(JWT/    │ │(Ingest │ │(Gemini) │ │(Builder +  │
│ OAuth)  │ │+Clean) │ │         │ │PDF Export) │
└──────┬──┘ └────┬───┘ └───┬─────┘ └─────┬──────┘
       │         │          │             │
┌──────▼─────────▼──────────▼─────────────▼──────┐
│                  CORE SERVICES LAYER            │
│  ┌──────────────┐  ┌──────────────────────────┐ │
│  │  PostgreSQL  │  │   Redis (Cache + Queue)  │ │
│  │  (Main DB +  │  │   Celery Workers         │ │
│  │   pgvector)  │  └──────────────────────────┘ │
│  └──────────────┘                               │
│  ┌──────────────┐  ┌──────────────────────────┐ │
│  │  MinIO / S3  │  │   DuckDB (In-process     │ │
│  │  (File Store)│  │   analytical queries)    │ │
│  └──────────────┘  └──────────────────────────┘ │
└─────────────────────────────────────────────────┘
                      │
┌─────────────────────▼───────────────────────────┐
│               EXTERNAL SERVICES                 │
│  Google Gemini API │ Stripe │ Google OAuth      │
│  Resend (Email)    │ Sentry │ PostHog           │
└─────────────────────────────────────────────────┘
```

### Architecture Decisions

**Modular Monolith for MVP** — single deployable backend with clean service boundaries. Each "service" is a Python module, not a separate server. Can be split into microservices at scale without rewriting logic.

**DuckDB for file analytics** — runs in-process, zero infrastructure, handles files up to ~10GB, queries are 10–100x faster than Pandas for analytical workloads. No separate analytics cluster needed for MVP.

**Celery + Redis for background jobs** — EDA pipelines, data cleaning, and PDF generation are slow (5–30 seconds). Running them as background Celery tasks means the API returns immediately and the frontend polls or receives a webhook when done.

---

## 10. Tech Stack — Full Breakdown

### Frontend

| Layer | Technology | Why |
|---|---|---|
| Framework | Next.js 15 (App Router) | Streaming AI responses, SSR, best DX in 2026 |
| UI | React 19 | Concurrent rendering, optimized for streaming |
| Styling | Tailwind CSS 4 | Fast iteration, utility-first |
| Components | shadcn/ui | Accessible, customizable |
| Charts | Recharts + Plotly.js | Recharts for standard, Plotly for advanced statistical charts |
| Tables | TanStack Table | Powerful client-side sort, filter, pagination for data display |
| State | Zustand | Lightweight, no boilerplate |
| Data fetching | TanStack Query v5 | Cache, background refetch, loading states |
| Forms | React Hook Form + Zod | Type-safe form validation |
| SQL Editor | Monaco Editor (React) | VS Code-style editor for SQL queries |
| AI Streaming | Vercel AI SDK | Token-by-token streaming from Gemini to the UI |
| Auth (client) | NextAuth.js v5 | Google OAuth + credential auth |
| Drag & Drop | dnd-kit | Dashboard canvas builder |

### Backend

| Layer | Technology | Why |
|---|---|---|
| Framework | FastAPI 0.115+ (Python 3.12) | Async-first, Pydantic validation, AI ecosystem native |
| ASGI Server | Uvicorn + Gunicorn | Production-grade async server |
| ORM | SQLAlchemy 2.0 (async) + Alembic | Async ORM + database migrations |
| Task Queue | Celery 5 + Redis 7 + Celery Beat | Background jobs for EDA, cleaning, PDF, Insights Agent scheduling |
| In-process Analytics | DuckDB 1.x | Run SQL on CSV/Excel/Parquet in memory — no ETL needed |
| Cleaning Engine | **Polars** (primary) + Pandas (compat) | Polars is 2–4× faster than Pandas on the clean path; Pandas retained for ecosystem compat |
| Data Parsing | openpyxl, python-multipart, python-magic | Excel parsing, multipart uploads, magic-byte file validation |
| DB Connectors | psycopg3, mysql-connector-python, snowflake-connector-python, google-cloud-bigquery | Postgres, MySQL, Snowflake, BigQuery |
| Cloud Storage | boto3 (S3), google-api-python-client (GDrive) | Cloud data source connectors |
| PDF Generation | WeasyPrint + kaleido (Plotly static export) | HTML → PDF; chart PNGs |
| SQL Safety | **sqlparse** (AST-based allowlist) | Replaces brittle keyword blocklist (see §17) |
| MCP Server | **`mcp` Python SDK (Anthropic, streamable HTTP transport)** | Expose InsightFlow as a tool to any MCP client |
| Validation | Pydantic v2 | Schema validation across all layers |
| Rate Limiting | slowapi | Per-IP / per-user limits |

### AI Stack (multi-provider, routed)

| Layer | Technology | Why |
|---|---|---|
| Primary LLM (SQL / tool-use) | **Anthropic Claude Sonnet 4.6** (`claude-sonnet-4-6`) | Highest enterprise SQL accuracy; native structured output; prompt caching |
| Long-context LLM (summaries / docs) | **Google Gemini 2.x Pro** | 1M-token context for dashboard/report summarization |
| Fast LLM (simple aggregations) | **Google Gemini 2.x Flash** | Cheap + fast fallback for trivial questions |
| SDKs | `anthropic`, `google-generativeai` | Official clients |
| Provider Abstraction | `BaseLLMProvider` interface in `ai_service` | Swap models without touching call sites; automatic failover |
| NL-to-SQL | Schema + **semantic-layer YAML** + 5 sample rows | Metric-injected prompts — biggest accuracy lever in 2026 |
| NL-to-Chart | Structured output (JSON schema) | Provider emits Recharts/Plotly config directly |
| Embeddings | `text-embedding-3-small` (OpenAI) **or** `text-embedding-004` (Google) | Configurable provider; used for query cache + dataset semantic search |
| Vector Store | **pgvector** (PostgreSQL extension) | Embeddings alongside relational data — no separate vector DB |
| Query Cache | pgvector cosine search over past `queries` | Recurring questions skip the LLM entirely |
| Prompt Cache | Anthropic prompt caching + Gemini implicit caching | ~70% token cost reduction on static schema/metric blocks |
| Prompt Layer | Custom Python dataclasses (no LangChain for MVP) | Less overhead, more control |
| Eval | `promptfoo` + custom NL→SQL test suite (50+ golden questions per sample dataset) | Regression-check every prompt change |

**Model routing strategy:**
- Default for NL→SQL: **Claude Sonnet 4.6** (best structured SQL accuracy in 2026 evals)
- Long-context summarization (PDF reports, dataset summaries): **Gemini Pro**
- Trivial single-table aggregations (heuristic: ≤ 60 chars, no "why/explain/compare"): **Gemini Flash**
- Failover: Claude timeout/5xx → retry once → fall back to Gemini Pro
- Cache repeated identical questions via pgvector (similarity ≥ 0.92, 1-hour freshness)

### Database & Storage

| Layer | Technology | Why |
|---|---|---|
| Primary DB | PostgreSQL 16 + pgvector + pgcrypto | Users, workspaces, metadata, dashboards, query history, embeddings |
| Cache | Redis 7 (Upstash serverless) | Session cache, refresh-token blocklist, Celery broker, rate limiting |
| File Storage | AWS S3 (MinIO for local dev) | Uploaded CSV/Excel/Parquet files |
| Analytical Engine (MVP) | DuckDB 1.x in-process | Files up to ~10GB on a single Render worker; SQL-native |
| Analytical Engine (scale path) | **MotherDuck** (managed cloud DuckDB) | Drop-in scale for Business-tier customers; same SQL, multi-GB+ |

### Infrastructure & DevOps

| Layer | Technology | Why |
|---|---|---|
| Frontend Deploy | Vercel | Zero-config Next.js, global CDN |
| Backend Deploy | Render (MVP) → AWS ECS/Fargate (scale) | Simple Docker-based deploy; Railway is alternative |
| Database Hosting | Neon (serverless PostgreSQL) | Serverless PostgreSQL — free tier, auto-scaling |
| Containerization | Docker + Docker Compose | Consistent local dev environment |
| CI/CD | GitHub Actions | Automated test + deploy pipeline |
| Monitoring | Sentry | Error tracking for frontend + backend |
| Analytics | PostHog | Product analytics, funnels, feature flags |
| Email | Resend | Welcome emails, billing alerts, report digests |
| Payments | Stripe | Subscription billing, webhooks, customer portal |

---

## 10.5 Deployment Profiles (v3.1 — added for builders without a credit card)

Everything above describes **Profile A: Production** — the target stack once revenue justifies paid services (and the founder has a credit card to sign up for them).

For initial portfolio / pre-revenue deployment by a builder without a credit card, we additionally support **Profile B: Bootstrap (zero-CC, $0/mo)**. Every infrastructure choice has a documented no-CC alternative that the PRD/directive marks with `v3.1` where relevant. The application code is identical between profiles — only environment variables, deployment targets, and three small architectural swaps differ.

### Side-by-side

| Concern | Profile A — Production | Profile B — Bootstrap (no-CC) |
|---|---|---|
| Frontend | Vercel Pro + custom domain | **Vercel Hobby** (`*.vercel.app`, non-commercial) |
| Backend web | Render Web Service (always-on) | **Render Free Web** (sleeps 15min, ~45s cold start) |
| Celery worker | Render Background Worker | **In-process FastAPI `BackgroundTasks`** (no Celery) |
| Celery Beat | Render Background Worker | **GitHub Actions cron** → POST to protected `/internal/cron/*` endpoint |
| Primary DB | Neon Postgres + pgvector | **Supabase Free** (500 MB Postgres + pgvector + bundled auth + storage) |
| Redis | Upstash Pay-as-you-go | **Upstash Free** (256 MB, 500K cmd/mo) — only for rate limit + simple cache |
| Object storage | AWS S3 + presigned URLs | **Cloudflare R2 Free** (10 GB, $0 egress) — same S3 API; or Supabase Storage if all-in |
| LLM — NL→SQL | Claude Sonnet 4.6 (Anthropic) | **Gemini 2.5 Flash only** (Google AI Studio free key: 1500 req/day, 15 RPM) |
| LLM — long-context | Gemini Pro | Gemini Flash (Pro is paid since Apr 2026) |
| Embeddings | OpenAI `text-embedding-3-small` | **`text-embedding-004`** (Google, free with same key) — pgvector dim 768 instead of 1536 |
| Billing | Stripe (subscriptions + metered overage) | **Disabled** — `BILLING_ENABLED=false`, all users default to "pro" effective plan |
| Email | Resend (3K/mo free, scaled) | **Resend Free** (3K/mo, 100/day) — same SDK |
| Error tracking | Sentry Team | **Sentry Developer** (5K events/mo) |
| Analytics | PostHog Cloud | **PostHog Cloud Free** (1M events/mo) |
| Domain | `insightflow.ai` (Namecheap, ~$10/yr) | `*.vercel.app` + `*.onrender.com` |
| MCP server URL | `https://api.insightflow.ai/mcp` | `https://<your-app>.onrender.com/mcp` |
| Monthly cost | ~$80–$300 + LLM | **$0** |

### What you give up in Profile B

- **Cold starts** on first request after idle (~45s) — bad for casual demo links, fine for users who keep the tab open
- **No Stripe** = no revenue path until you upgrade; tier gating is disabled
- **Lower AI accuracy** — Gemini Flash is below Claude Sonnet on enterprise SQL benchmarks; semantic layer compensates substantially
- **No commercial use** on Vercel Hobby (it's portfolio-only; flip to Pro when ready)
- **No custom domain** unless you pay ~$10/yr for one
- **Tighter rate limits** — 15 Gemini req/min hard cap; serve users in series, not parallel

### Switching profiles later

Every Profile B substitution is gated on an environment variable:

```bash
DEPLOYMENT_PROFILE=bootstrap   # 'production' | 'bootstrap'
BILLING_ENABLED=false
WORKER_MODE=in_process          # 'in_process' | 'celery'
SCHEDULER_MODE=github_actions   # 'github_actions' | 'celery_beat'
LLM_DEFAULT_PROVIDER=gemini-flash
LLM_FAILOVER_PROVIDER=gemini-flash
EMBEDDING_PROVIDER=google       # 'google' | 'openai'
```

To upgrade to Profile A: provision the paid services, flip these env vars, switch the embedding dimension in the `ai_query_cache` migration (768 → 1536), and add the Stripe price IDs. No application-code rewrites required.

---

## 11. Database Schema

### Users
```sql
CREATE TABLE users (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name        VARCHAR(255) NOT NULL,
  email       VARCHAR(255) UNIQUE NOT NULL,
  password    VARCHAR(255),           -- null for OAuth users
  provider    VARCHAR(50),            -- 'email' | 'google'
  plan        VARCHAR(20) DEFAULT 'free',  -- 'free' | 'pro' | 'business'
  stripe_id   VARCHAR(255),
  created_at  TIMESTAMP DEFAULT NOW(),
  updated_at  TIMESTAMP DEFAULT NOW()
);
```

### Workspaces
```sql
CREATE TABLE workspaces (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id    UUID REFERENCES users(id) ON DELETE CASCADE,
  name        VARCHAR(255) NOT NULL,
  created_at  TIMESTAMP DEFAULT NOW()
);

CREATE TABLE workspace_members (
  workspace_id UUID REFERENCES workspaces(id) ON DELETE CASCADE,
  user_id      UUID REFERENCES users(id) ON DELETE CASCADE,
  role         VARCHAR(20) DEFAULT 'viewer',  -- 'owner' | 'editor' | 'viewer'
  PRIMARY KEY (workspace_id, user_id)
);
```

### Datasets
```sql
CREATE TABLE datasets (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id    UUID REFERENCES workspaces(id) ON DELETE CASCADE,
  user_id         UUID REFERENCES users(id),
  name            VARCHAR(255) NOT NULL,
  source_type     VARCHAR(50) NOT NULL,   -- 'csv'|'excel'|'postgres'|'mysql'|'snowflake'|'bigquery'|'api'|'s3'|'gdrive'
  file_path       TEXT,                   -- S3 path for uploaded files
  connection      JSONB,                  -- Fernet-encrypted connection config for DB/API sources
  schema_info     JSONB,                  -- column names, types, null%, unique counts
  row_count       INTEGER,
  col_count       INTEGER,
  eda_status      VARCHAR(20) DEFAULT 'pending',  -- 'pending' | 'running' | 'done' | 'failed'
  eda_report      JSONB,                  -- full EDA output
  ai_summary      TEXT,                   -- LLM-generated plain-English summary
  kpis            JSONB,                  -- auto-detected KPI cards
  cleaning_report JSONB,                  -- per-column cleaning actions
  refresh_cadence VARCHAR(20),            -- 'manual'|'hourly'|'daily'|'weekly' (Insights Agent)
  last_refreshed  TIMESTAMPTZ,
  created_at      TIMESTAMPTZ DEFAULT NOW(),
  updated_at      TIMESTAMPTZ DEFAULT NOW()
);
```

### Metrics (semantic / metric layer — new in v3.0)
```sql
CREATE TABLE metrics (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id   UUID NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
  -- 'dimension' or 'measure'
  kind         VARCHAR(20) NOT NULL,
  name         VARCHAR(100) NOT NULL,            -- canonical metric name e.g. 'revenue'
  expression   TEXT NOT NULL,                    -- SQL expression e.g. 'SUM(amount)'
  data_type    VARCHAR(20),                      -- 'numeric'|'categorical'|'time'
  grain        VARCHAR(20),                      -- 'day'|'week'|'month' for time dims
  format       VARCHAR(20),                      -- 'currency'|'percent'|'count' (display hint)
  description  TEXT,                             -- shown to the LLM as natural-language context
  is_active    BOOLEAN DEFAULT TRUE,
  created_at   TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE (dataset_id, name)
);
CREATE INDEX idx_metrics_dataset ON metrics(dataset_id);
```

### Queries
```sql
CREATE TABLE queries (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id      UUID REFERENCES datasets(id) ON DELETE CASCADE,
  user_id         UUID REFERENCES users(id),
  type            VARCHAR(20) NOT NULL,   -- 'ai' | 'sql' | 'agent' | 'mcp'
  provider        VARCHAR(30),            -- 'claude-sonnet-4-6'|'gemini-pro'|'gemini-flash'|null
  input_text      TEXT,                   -- user's natural language question or SQL
  generated_sql   TEXT,                   -- AI-generated or user-written SQL
  result_data     JSONB,                  -- result rows (truncated to 1000)
  chart_config    JSONB,                  -- Recharts/Plotly config output
  ai_insight      TEXT,                   -- AI-generated commentary
  confidence      REAL,                   -- model-reported confidence (0.0–1.0)
  cache_hit       BOOLEAN DEFAULT FALSE,  -- served from pgvector cache, no LLM call
  execution_ms    INTEGER,
  tokens_in       INTEGER,                -- for cost accounting
  tokens_out      INTEGER,
  is_pinned       BOOLEAN DEFAULT FALSE,
  created_at      TIMESTAMPTZ DEFAULT NOW()
);
```

### AI Query Cache (pgvector embedding lookup — new in v3.0)
```sql
CREATE TABLE ai_query_cache (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  dataset_id    UUID NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
  question      TEXT NOT NULL,
  embedding     vector(1536) NOT NULL,   -- text-embedding-3-small dim; configurable
  query_id      UUID NOT NULL REFERENCES queries(id) ON DELETE CASCADE,
  expires_at    TIMESTAMPTZ NOT NULL,    -- TTL: 1 hour
  created_at    TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_ai_cache_embedding ON ai_query_cache USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
CREATE INDEX idx_ai_cache_user_dataset ON ai_query_cache(user_id, dataset_id);
CREATE INDEX idx_ai_cache_expires ON ai_query_cache(expires_at);  -- nightly sweep
```

### Insights (proactive Insights Agent output — new in v3.0)
```sql
CREATE TABLE insights (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id      UUID NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
  workspace_id    UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  kind            VARCHAR(30) NOT NULL,    -- 'anomaly'|'trend'|'forecast'|'data_quality'
  severity        VARCHAR(20) NOT NULL,    -- 'info'|'warning'|'critical'
  narrative       TEXT NOT NULL,           -- AI-written plain-English explanation
  evidence_sql    TEXT,                    -- the SQL that surfaced the finding
  evidence_data   JSONB,                   -- the rows that prove it
  suggested_action TEXT,                   -- optional next step
  delivered_via   JSONB DEFAULT '[]',      -- ['in_app','email','slack'] channels delivered to
  dismissed_at    TIMESTAMPTZ,
  acknowledged_by UUID REFERENCES users(id),
  created_at      TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_insights_workspace_unread ON insights(workspace_id, dismissed_at) WHERE dismissed_at IS NULL;
CREATE INDEX idx_insights_dataset_created ON insights(dataset_id, created_at DESC);
```

### Reports (PDF generation tracking — new in v3.0)
```sql
CREATE TABLE reports (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       UUID NOT NULL REFERENCES users(id),
  workspace_id  UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
  dataset_id    UUID REFERENCES datasets(id) ON DELETE SET NULL,
  dashboard_id  UUID REFERENCES dashboards(id) ON DELETE SET NULL,
  status        VARCHAR(20) NOT NULL DEFAULT 'generating',  -- 'generating'|'done'|'failed'
  options       JSONB,                                       -- {include_kpis, include_charts, ...}
  pdf_path      TEXT,                                        -- S3 key once done
  error         TEXT,                                        -- failure reason if status='failed'
  created_at    TIMESTAMPTZ DEFAULT NOW(),
  completed_at  TIMESTAMPTZ
);
CREATE INDEX idx_reports_user_created ON reports(user_id, created_at DESC);
```

### API Keys (for MCP server access — new in v3.0)
```sql
CREATE TABLE api_keys (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name          VARCHAR(255) NOT NULL,            -- user-supplied label e.g. 'Claude Desktop'
  key_hash      VARCHAR(255) NOT NULL UNIQUE,     -- sha256 of plaintext; plaintext shown once
  prefix        VARCHAR(12) NOT NULL,             -- first 8 chars for UI display 'ifk_abc123…'
  last_used_at  TIMESTAMPTZ,
  revoked_at    TIMESTAMPTZ,
  created_at    TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_api_keys_user ON api_keys(user_id);
```

### Dashboards
```sql
CREATE TABLE dashboards (
  id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  workspace_id  UUID REFERENCES workspaces(id) ON DELETE CASCADE,
  user_id       UUID REFERENCES users(id),
  name          VARCHAR(255) NOT NULL,
  layout_json   JSONB NOT NULL,           -- dnd-kit grid layout + widget configs
  is_public     BOOLEAN DEFAULT FALSE,
  public_slug   VARCHAR(100) UNIQUE,      -- for share links
  created_at    TIMESTAMP DEFAULT NOW(),
  updated_at    TIMESTAMP DEFAULT NOW()
);
```

### Usage Tracking
```sql
CREATE TABLE usage_events (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id     UUID REFERENCES users(id),
  event_type  VARCHAR(50) NOT NULL,   -- 'ai_query' | 'sql_query' | 'pdf_export'
  metadata    JSONB,
  created_at  TIMESTAMP DEFAULT NOW()
);

CREATE TABLE monthly_usage (
  user_id     UUID REFERENCES users(id),
  month       DATE NOT NULL,           -- first day of month
  ai_queries  INTEGER DEFAULT 0,
  sql_queries INTEGER DEFAULT 0,
  exports     INTEGER DEFAULT 0,
  PRIMARY KEY (user_id, month)
);
```

---

## 12. Project Folder Structure

```
insightflow-ai/
│
├── frontend/                          # Next.js 15 application
│   ├── app/
│   │   ├── (auth)/                   # Login, signup pages
│   │   ├── (dashboard)/              # Protected app routes
│   │   │   ├── datasets/             # Dataset list + detail pages
│   │   │   ├── chat/                 # AI chat interface
│   │   │   ├── dashboards/           # Dashboard builder + viewer
│   │   │   ├── reports/              # PDF report generator
│   │   │   └── settings/             # Account, billing, workspace
│   │   ├── layout.tsx
│   │   └── page.tsx                  # Landing page
│   ├── components/
│   │   ├── ui/                       # shadcn/ui base components
│   │   ├── charts/                   # Recharts + Plotly wrappers
│   │   ├── dashboard/                # Dashboard builder components
│   │   ├── data-table/               # TanStack Table components
│   │   ├── chat/                     # AI chat UI components
│   │   └── upload/                   # File upload components
│   ├── lib/
│   │   ├── api.ts                    # API client (typed fetch)
│   │   ├── auth.ts                   # NextAuth config
│   │   └── utils.ts
│   ├── store/                        # Zustand state stores
│   └── types/                        # Shared TypeScript types
│
├── backend/                          # FastAPI application
│   ├── app/
│   │   ├── main.py                   # FastAPI app entry point
│   │   ├── config.py                 # Settings / env config
│   │   ├── api/                      # Route handlers
│   │   │   ├── auth.py
│   │   │   ├── datasets.py
│   │   │   ├── queries.py
│   │   │   ├── dashboards.py
│   │   │   ├── reports.py
│   │   │   └── billing.py
│   │   ├── services/                 # Business logic
│   │   │   ├── ai_service.py         # Gemini API calls, prompt building
│   │   │   ├── etl_service.py        # Ingest, clean, store datasets
│   │   │   ├── eda_service.py        # EDA computation pipeline
│   │   │   ├── kpi_service.py        # KPI auto-detection + calculation
│   │   │   ├── query_service.py      # DuckDB + DB connector execution
│   │   │   ├── pdf_service.py        # WeasyPrint PDF generation
│   │   │   └── storage_service.py    # S3/GDrive file handling
│   │   ├── models/                   # SQLAlchemy ORM models
│   │   │   ├── user.py
│   │   │   ├── dataset.py
│   │   │   ├── query.py
│   │   │   └── dashboard.py
│   │   ├── schemas/                  # Pydantic request/response schemas
│   │   ├── workers/                  # Celery background tasks
│   │   │   ├── eda_worker.py         # Async EDA computation
│   │   │   ├── cleaning_worker.py    # Async data cleaning
│   │   │   └── report_worker.py      # Async PDF generation
│   │   ├── database/
│   │   │   ├── connection.py         # PostgreSQL + DuckDB connection
│   │   │   └── migrations/           # Alembic migrations
│   │   └── middleware/
│   │       ├── auth.py               # JWT validation middleware
│   │       └── rate_limit.py         # Usage limit enforcement
│   └── tests/
│       ├── test_api/
│       ├── test_services/
│       └── test_workers/
│
├── ai/                               # AI prompt templates + evaluation
│   ├── prompts/
│   │   ├── nl_to_sql.py              # Schema-injected SQL generation prompts
│   │   ├── chart_config.py           # Chart specification generation
│   │   ├── eda_summary.py            # EDA plain-English summary
│   │   └── insight_gen.py            # Business insight generation
│   └── evals/                        # Prompt quality evaluation scripts
│
├── sql/
│   ├── schema.sql                    # Full database schema
│   └── seed.sql                      # Sample data for development
│
├── datasets/                         # Sample datasets for testing/demo
│   ├── sales_sample.csv
│   ├── ecommerce_orders.csv
│   └── customer_churn.xlsx
│
├── docker/
│   ├── Dockerfile.frontend
│   ├── Dockerfile.backend
│   └── docker-compose.yml
│
├── .github/
│   └── workflows/
│       ├── test.yml                  # Run tests on PR
│       └── deploy.yml                # Deploy on merge to main
│
├── docs/
│   ├── architecture.md
│   ├── api.md
│   └── setup.md
│
└── README.md
```

---

## 13. Data Flow & AI Pipeline

### Pipeline 1: File Upload + Auto-Cleaning + EDA

```
User uploads CSV/Excel
        │
        ▼
FastAPI receives → validates type & size
        │
        ▼
File saved to S3 → metadata row created in PostgreSQL (status: pending)
        │
        ▼
Celery task triggered (returns job_id to frontend immediately)
        │
        ▼
Worker: DuckDB loads file
        │
        ▼
Data Cleaning:
  ├── Type inference (string → datetime, numeric)
  ├── Null handling (fill median/mode or flag)
  ├── Duplicate detection + removal
  └── Outlier flagging (IQR method)
        │
        ▼
EDA Computation:
  ├── Row/col counts
  ├── Per-column stats (mean, std, percentiles, null%, cardinality)
  ├── Distribution sampling
  ├── Correlation matrix
  └── Auto-chart suggestions
        │
        ▼
KPI Detection:
  ├── Detect domain (sales/orders/customers/ops)
  ├── Compute relevant KPIs
  └── Format for display
        │
        ▼
Gemini API: EDA results → plain-English dataset summary
        │
        ▼
All results saved to PostgreSQL (status: done)
Frontend notified → User sees full report in < 30 seconds
```

### Pipeline 2: Natural Language Query (AI Chat) — multi-provider, cached, metric-aware

```
User types: "Show me monthly revenue by region for 2024"
        │
        ▼
FastAPI receives query + dataset_id
        │
        ▼
[1] Embedding Cache Lookup (pgvector)
    - Embed question via text-embedding-3-small
    - Cosine search ai_query_cache WHERE user=u AND dataset=d AND expires_at > NOW()
    - If top match cosine ≥ 0.92 → load cached query result, mark cache_hit=true, return
        │ (cache miss)
        ▼
[2] Context Builder
    - schema_info from datasets row
    - metrics (semantic layer) from metrics table for this dataset
    - 5 sample rows from DuckDB / connector
    - last 3 conversation turns
    - Mark schema + metrics block as a cacheable prefix (Anthropic prompt cache)
        │
        ▼
[3] Model Router
    - Default → Claude Sonnet 4.6 (SQL accuracy)
    - If "why/explain/compare/predict" OR > 100 chars → Claude Sonnet (deeper reasoning)
    - If ≤ 60 chars + single aggregation pattern → Gemini Flash (cheap)
    - If user explicitly requested long summary → Gemini Pro (1M context)
        │
        ▼
[4] Provider call (structured output / JSON schema)
    Returns: { sql, chart_type, chart_config, insight, followups, confidence }
        │
        ▼
[5] SQL Safety Validator (sqlparse AST)
    - Parse to statements
    - Allow only SELECT / WITH
    - Reject DROP/DELETE/UPDATE/INSERT/CREATE/ALTER/ATTACH/COPY/TRUNCATE
    - Reject multi-statement (split by ';' must yield 1 effective statement)
    - Append LIMIT 1000 if no LIMIT present
        │
        ▼
[6] Execute via DuckDB (files) or connector (Postgres/MySQL/Snowflake/BigQuery)
    Timeout: 30s. Row cap: 1000.
        │
        ▼
[7] Stream chart_config + insight to frontend (Vercel AI SDK)
    Recharts renders chart in real-time as tokens arrive
    AI insight card appears: "Revenue peaked in October ($2.4M) driven by North region"
    Confidence badge shown if confidence < 0.7
        │
        ▼
[8] Persist:
    - queries row (with provider, tokens_in/out, execution_ms, cache_hit)
    - ai_query_cache row (embedding + query_id + expires_at = NOW() + 1hr)
    - usage_events row + monthly_usage increment
        │
        ▼
Follow-up suggestions rendered as clickable chips
```

### Pipeline 4: Insights Agent (scheduled, push)

```
Celery Beat fires per-dataset cadence (hourly/daily/weekly)
        │
        ▼
For each numeric / time-series column flagged as "watched":
        │
        ├──> Pull last N days of data via DuckDB / connector
        │
        ├──> Forecast next point via Claude Sonnet (LLM-as-forecaster)
        │    Compare actual vs predicted. If |delta| > 2σ → flag.
        │
        └──> Run Mann-Kendall trend test on rolling 28-day window.
             If trend p < 0.05 AND slope-magnitude > 5%/week → flag.
        │
        ▼
For each flag, compose narrative:
  - Claude Sonnet with: column name, actual, predicted, delta,
    dataset metric YAML, optional dimension breakdown
  - Output: { severity, narrative, suggested_action }
        │
        ▼
Insert insights row
        │
        ▼
Deliver via user-configured channels:
  - In-app feed (always)
  - Email digest (Resend, batched daily)
  - Slack webhook (if configured)
```

### Pipeline 5: MCP Tool Call (external agent)

```
External agent (Claude Desktop, Cursor, etc.) → POST /mcp (streamable HTTP)
        │
        ▼
MCP auth: Bearer <ifk_… API key> → resolve user via api_keys.key_hash
        │
        ▼
Dispatch by MCP tool name (list_datasets / query_dataset / get_insights / …)
        │
        ▼
For query_dataset: reuse the same Pipeline 2 (cache → router → execute)
        │
        ▼
Return MCP-formatted response (text + structured content)
Long-running ops use the MCP Tasks primitive (async, agent polls)
```

### Pipeline 3: PDF Report Generation

```
User clicks "Generate Report"
        │
        ▼
FastAPI triggers Celery report worker (returns job_id)
        │
        ▼
Worker collects:
  ├── Dashboard widget configs
  ├── KPI card values
  ├── Top 3-5 chart query results
  └── Dataset metadata
        │
        ▼
Gemini API: generate executive summary (2–3 paragraphs)
        │
        ▼
HTML report template rendered with Jinja2:
  - Company logo (if set)
  - Executive summary
  - KPI table
  - Chart images (Plotly server-side render → PNG)
  - Data preview table
        │
        ▼
WeasyPrint converts HTML → PDF
PDF saved to S3 → presigned download URL returned to frontend
```

---

## 14. UI/UX Design Principles

### Design Philosophy
- **Dual-mode interface:** Simple mode (chat-first, one-click charts) for non-technical users; Power mode (SQL editor, full schema explorer, advanced chart config) for analysts
- **Progressive disclosure:** Advanced features hidden by default, revealed contextually
- **AI as co-pilot, not autopilot:** AI suggests queries and insights; user approves before anything runs
- **Speed as a feature:** Streaming AI responses, optimistic UI updates, skeleton loaders throughout

### Key Screens

**Onboarding / Connect Data**
- 4-step wizard: Choose source → Configure → Preview data → EDA runs
- Visual connector cards: Upload icon, Database icon, API icon, S3 icon, GDrive icon

**Dataset Home**
- Dataset cards with EDA status indicator
- "Ask AI" and "SQL Query" quick-action buttons per dataset
- KPI summary strip at top when data is loaded

**AI Chat Interface**
- Split-pane: Chat panel left (60%), live chart/table right (40%)
- Streaming AI text with typewriter effect
- Chart appears as AI is still speaking
- Suggested question chips below input

**SQL Query Editor**
- Monaco editor with SQL syntax highlighting and autocomplete
- Schema sidebar (column names, types)
- Results panel below (TanStack Table)
- "Pin to Dashboard" button on results

**Dashboard Builder**
- Grid canvas with snap-to-grid
- Widget sidebar (drag from here)
- Real-time collaborative preview (future)

**Report Generator**
- Preview of PDF content before export
- Toggle sections (KPIs, charts, data preview)
- Download button with progress indicator

**Metric Editor (new in v3.0)**
- Side panel on dataset detail page
- Auto-generated metrics shown as cards (dimension vs measure tag)
- Click-to-edit name, expression, description, format
- "Test metric" button — runs the expression and shows the result
- "Export as YAML" button (for version control via git)

**Insights Feed (new in v3.0)**
- Persistent left-rail badge with unread count
- Slide-over panel with insight cards: severity color, narrative, evidence chart, dismiss/snooze actions
- Per-dataset filter; per-severity filter
- "Configure cadence" link per dataset

**MCP / API Keys (new in v3.0)**
- Settings → "API Keys & Integrations" page
- "Create API key" → modal showing plaintext ONCE with copy button
- Connection-recipe cards: "Use in Claude Desktop", "Use in Cursor", "Use with Python"
- List of keys with prefix, name, last_used_at, revoke button

**Public Demo (new in v3.0)**
- `/demo` landing page (no signup) with 2–3 preloaded datasets
- Same chat UI as authenticated app; result shows "Sign up to save / share / export"
- Per-IP rate limit (5 AI queries/hour)

---

## 15. API Design Overview

### Base URL
```
https://api.insightflow.ai/v1
```

### Authentication
```
POST   /auth/register
POST   /auth/login
POST   /auth/refresh
DELETE /auth/logout
GET    /auth/me
```

### Data Sources
```
POST   /sources/upload          # Upload CSV/Excel/Parquet
POST   /sources/database        # Connect PostgreSQL/MySQL
POST   /sources/warehouse       # Connect Snowflake/BigQuery
POST   /sources/api             # Connect REST API
POST   /sources/s3              # Connect S3 bucket
POST   /sources/gdrive          # Connect Google Drive
GET    /sources                 # List all sources
GET    /sources/{id}            # Source details + schema
DELETE /sources/{id}            # Disconnect source
GET    /sources/{id}/eda        # EDA report + AI summary
GET    /sources/{id}/kpis       # Auto-generated KPIs
POST   /sources/{id}/preview    # Data preview (100 rows)
GET    /sources/{id}/clean      # Data cleaning report
PUT    /sources/{id}/cadence    # Set Insights Agent refresh cadence
```

### Metrics (semantic layer — new in v3.0)
```
GET    /sources/{id}/metrics    # List metrics (dimensions + measures)
POST   /sources/{id}/metrics    # Create metric
PUT    /metrics/{id}            # Update metric
DELETE /metrics/{id}            # Delete metric
POST   /sources/{id}/metrics/autogenerate  # Re-run LLM auto-discovery of metrics from schema
GET    /sources/{id}/metrics/yaml          # Export as YAML
POST   /sources/{id}/metrics/yaml          # Import from YAML (incl. dbt/Cube format on roadmap)
```

### Queries
```
POST   /queries/ai              # NL query → SQL → chart + insight (streaming, multi-provider)
POST   /queries/sql             # Manual SQL query execution (sqlparse AST validated)
GET    /queries                 # Query history (filter by source_id)
GET    /queries/{id}            # Get specific query result
POST   /queries/{id}/refine     # Refine previous query
POST   /queries/{id}/pin        # Toggle pin for dashboard widgets
POST   /queries/{id}/feedback   # Thumbs up/down — feeds eval set
```

### Insights (new in v3.0)
```
GET    /insights                # List for user's workspace (paginated, ?dataset_id=, ?since=)
GET    /insights/unread/count   # Badge counter
POST   /insights/{id}/dismiss   # Mark dismissed
POST   /insights/{id}/snooze    # Snooze N days
POST   /insights/run            # Manually trigger Insights Agent for a dataset
```

### MCP server (new in v3.0)
```
ANY    /mcp                     # MCP streamable HTTP transport endpoint
                                # Auth: Bearer <api_key>
                                # Tools: list_datasets, get_dataset_schema,
                                #        get_dataset_metrics, query_dataset,
                                #        run_sql, get_insights, get_kpis
GET    /api-keys                # List user's MCP API keys (prefix only)
POST   /api-keys                # Create new (plaintext shown ONCE)
DELETE /api-keys/{id}           # Revoke
```

### Demo (no auth, new in v3.0)
```
GET    /demo/datasets           # List preloaded demo datasets
POST   /demo/queries/ai         # Try the AI chat against a demo dataset
                                # Per-IP rate limit: 5 queries / hour
```

### Dashboards
```
POST   /dashboards              # Create dashboard
GET    /dashboards              # List dashboards
GET    /dashboards/{id}         # Get dashboard + widgets
PUT    /dashboards/{id}         # Update layout
DELETE /dashboards/{id}         # Delete dashboard
POST   /dashboards/{id}/share   # Generate share link
```

### Reports
```
POST   /reports                 # Trigger PDF report generation
GET    /reports/{job_id}        # Poll generation status
GET    /reports/{id}/download   # Get presigned S3 download URL
```

### Billing
```
GET    /billing/usage           # Current month usage stats
GET    /billing/plans           # Available plans + features
POST   /billing/checkout        # Create Stripe checkout session
GET    /billing/portal          # Stripe customer portal URL
POST   /billing/webhook         # Stripe lifecycle webhook
```

---

## 16. Pricing & Monetization

### Tier Structure

| Feature | Free | Pro ($19/mo) | Business ($49/mo) |
|---|---|---|---|
| Data sources | 3 | 10 | Unlimited |
| File upload size | 10 MB | 500 MB | 2 GB |
| AI queries / month (included) | 50 | 1,000 | 10,000 |
| **AI overage (usage-based, opt-in)** | n/a | $0.02 / query | $0.015 / query |
| SQL queries / month | 100 | Unlimited | Unlimited |
| Dashboards | 3 | 20 | Unlimited |
| PDF report exports | ❌ | 5 / month | Unlimited |
| Semantic / metric layer | ✅ (up to 10 metrics/dataset) | ✅ Unlimited | ✅ Unlimited |
| Insights Agent (scheduled) | Daily, 1 dataset | Daily, all datasets | Hourly, all datasets |
| Insight delivery channels | In-app | + Email | + Email + Slack + Webhook |
| **MCP server access** | ❌ | ✅ (1 API key) | ✅ (10 API keys) |
| PostgreSQL / MySQL | ❌ | ✅ | ✅ |
| Snowflake / BigQuery | ❌ | ❌ | ✅ |
| REST API connector | ❌ | ✅ | ✅ |
| S3 / Google Drive | ❌ | ❌ | ✅ |
| KPI auto-generation | Basic (3 KPIs) | Full | Full |
| Dashboard sharing | Public link | Public + private | Team workspace |
| Data refresh | Manual | Daily | Hourly |
| Custom report logo | ❌ | ❌ | ✅ |
| Priority support | ❌ | Email | Chat + Email |
| Public demo (`/demo`) | Open to all — 5 queries/hr per IP | | |

### Pricing Logic
- Free tier + public demo drive self-serve acquisition and surface core AI value before signup
- Pro ($19) targets individual analysts and power users — low enough to not need approval
- Business ($49) targets small teams who need PDF reports, sharing, warehouse connectors, and MCP
- **Usage-based overage** matches how LLM APIs bill — users who hit 1,000 queries don't get blocked, they just pay incrementally. Removes the "limit reached" friction that kills retention.
- Annual billing: 2 months free (Pro → $190/yr, Business → $490/yr)

### v3.1 — Profile B (no-CC) billing posture
Billing is **disabled** in Profile B. Specifically:
- `BILLING_ENABLED=false` short-circuits all `/billing/*` endpoints to 503
- The Stripe webhook handler is registered but immediately returns 200 without action
- Every authenticated user has effective plan = `pro` (DB column `users.plan` is ignored; `PLAN_LIMITS['pro']` applies — except `ai_overage_per_query_cents` is `None`, so over-limit users get a friendly 429 with "this demo deployment is unmetered; daily Gemini limit reached, try again tomorrow")
- The Pricing page renders a banner: *"Billing is disabled in this deployment. All features are available within the Gemini free-tier daily ceiling (1,500 queries/day shared across all users)."*
- Hard ceiling enforced at the workspace level to prevent a single user exhausting the daily Gemini quota: 200 AI queries/workspace/day on Profile B
- Upgrade path: set `BILLING_ENABLED=true`, add Stripe env vars, re-deploy — no code changes

---

## 17. Security & Compliance

### Data Security
- Uploaded files stored in S3 with server-side AES-256 encryption
- DB / warehouse credentials encrypted with Fernet (AES-128-CBC + HMAC) in PostgreSQL; decrypted in memory at query time only, never logged
- TLS 1.3 on all API communication
- JWT access tokens expire in 15 minutes; refresh tokens in 7 days
- Refresh-token revocation list in Redis (logout / suspected compromise)
- Row-level security: users can only access data in their own workspaces — enforced at the service layer, double-checked in route handlers

### SQL Safety (replaces keyword blocklist — 2026 update)
- All user- and AI-generated SQL is parsed with **sqlparse** to an AST
- Allowlist enforced: only `SELECT` and `WITH … SELECT` statements; reject everything else (DROP, DELETE, UPDATE, INSERT, CREATE, ALTER, ATTACH, COPY, TRUNCATE, EXEC, CALL, PRAGMA)
- Reject multi-statement payloads (count of executable statements after comment-stripping > 1 → block)
- Auto-append `LIMIT 1000` if no LIMIT is present
- Per-query execution timeout: 30s (DuckDB `statement_timeout`, Postgres `SET LOCAL statement_timeout`, equivalents for MySQL/Snowflake/BigQuery)
- Per-query memory cap on DuckDB (`SET memory_limit='2GB'` per connection)
- Quoted-identifier and SQL-comment escape attempts (`/* */`, `--`, `;--`) are normalized away during AST parse — keyword regex bypasses don't apply

### AI Privacy & Provider Posture
- Only schema (column names + types) + the metric YAML + 5 anonymized sample rows sent to any LLM provider
- Full dataset never leaves the server for AI processing
- Anthropic + Google API keys called with workspace-isolated payloads (no cross-user data in context)
- **Both providers are called with their "no training" defaults**: Anthropic's commercial API (no training on customer data); Google Gemini API (configurable via `disable_data_collection` for Workspace/Enterprise). Explicit privacy policy committing to this.
- Prompt caches store schema + metric blocks only — no row data is cached at the provider
- pgvector query cache stores question text + embedding + reference to internal `queries` row — no provider-side caching of user inputs
- All MCP API keys are stored as sha256 hashes; plaintext shown to user exactly once at creation

### Authentication Security
- Passwords hashed with bcrypt (cost factor 12)
- Google OAuth 2.0 with PKCE flow
- Rate limiting on auth endpoints: 10 attempts/minute per IP (slowapi)
- Rate limiting on AI queries: 60/min per user; SQL queries 120/min
- CSRF protection on all state-changing endpoints
- File uploads validated by magic-byte sniff (`python-magic`), not just extension
- All request bodies size-capped (JSON 2 MB, uploads per-plan limit)

### Compliance Roadmap
- MVP: GDPR-ready (data export + deletion), basic security posture
- v2.0: SOC 2 Type I audit
- v3.0: SOC 2 Type II + HIPAA (for healthcare analytics customers)

---

## 18. Week-by-Week Build Order (10 weeks to GA)

Phase mapping: W1 → Phase 0; W2 → Phase 1; W3–W4 → Phase 2; W5–W7 → Phase 3; W8 → Phase 4 + Phase 5; W9 → Phase 6 (Insights Agent + MCP); W10 → Phase 7 (test/security/launch).

### Week 1 — Foundation
- [ ] Monorepo setup: `apps/frontend` + `apps/backend` + `packages/shared-types`
- [ ] Next.js 15 app scaffolding (App Router, TypeScript strict)
- [ ] FastAPI scaffolding with Pydantic v2 + lifespan
- [ ] PostgreSQL schema (incl. metrics, ai_query_cache, insights, reports, api_keys) + Alembic migrations
- [ ] Enable pgcrypto + pgvector extensions
- [ ] Docker Compose for local dev (Postgres + Redis + backend + Celery worker + Celery Beat + frontend + MinIO)
- [ ] Auth system: JWT + Google OAuth (NextAuth v5 + FastAPI middleware)
- [ ] Fernet `ENCRYPTION_KEY` utility for DB credentials
- [ ] GitHub Actions CI pipeline (pytest + tsc --noEmit + eslint on PR)
- [ ] `.env.example` with every env var documented

### Week 2 — Auth + Workspaces
- [ ] Users + workspaces + workspace_members models
- [ ] `/auth/register`, `/auth/login`, `/auth/refresh`, `/auth/google`, `/auth/me`, `/auth/logout`
- [ ] bcrypt(12) hashing; refresh-token Redis blocklist on logout
- [ ] slowapi rate limits on auth endpoints
- [ ] Frontend `/login`, `/register`, NextAuth wiring, protected layout redirect
- [ ] 8+ pytest auth tests passing

### Week 3 — Data Ingestion (files + cleaning)
- [ ] S3/MinIO storage_service (upload, presigned URL, magic-byte validation)
- [ ] DuckDB integration: per-dataset connection cache, file load helpers
- [ ] **Polars** + Pandas cleaning_service (nulls, types, dedup, outlier flags, column-name normalization)
- [ ] Celery EDA worker; mark `eda_status` failed on exception
- [ ] EDA service (per-column stats, correlations, suggested_charts)
- [ ] KPI service (domain detection — sales/customers/operations/generic)
- [ ] `/sources/upload`, `/sources`, `/sources/{id}`, `/sources/{id}/preview`, delete
- [ ] Frontend: FileUpload + ConnectorSelector + Dataset list with status polling

### Week 4 — DB/Warehouse Connectors + Semantic Layer
- [ ] PostgreSQL + MySQL connectors (psycopg3, mysql-connector-python) with introspection
- [ ] Snowflake + BigQuery connectors with introspection
- [ ] REST API connector (validation + JSON schema sniff)
- [ ] S3 / Google Drive connectors (Business plan only)
- [ ] **Metric layer**: `metrics` table + service + `/sources/{id}/metrics` CRUD
- [ ] **Metric autogeneration**: LLM call at end of EDA worker — propose dimensions + measures from schema + KPIs
- [ ] Metric Editor UI (side panel on dataset detail page) with YAML export
- [ ] Encryption: connection credentials encrypted with Fernet, never logged
- [ ] EDA + cleaning + AI summary + KPIs + autogenerated metrics all visible on dataset detail page

### Week 5 — AI Layer (provider abstraction)
- [ ] `BaseLLMProvider` interface with implementations: `ClaudeProvider` (Anthropic SDK), `GeminiProvider` (google-generativeai)
- [ ] `model_router.py` — picks provider based on heuristic (see §10)
- [ ] Prompt builder: schema + metrics YAML + sample rows + history; mark static block as Anthropic prompt-cacheable
- [ ] NL→SQL prompt template (with structured output / JSON schema enforcement)
- [ ] **sqlparse** AST validator: SELECT/WITH allowlist, multi-statement reject, LIMIT 1000 auto-append
- [ ] DuckDB execution + Postgres/MySQL/Snowflake/BigQuery connector execution paths
- [ ] `/queries/ai`, `/queries/sql`, `/queries`, `/queries/{id}`, pin, feedback
- [ ] Provider failover: Claude 5xx/timeout → Gemini Pro

### Week 6 — Chat UI + SQL Editor + pgvector Cache
- [ ] AI chat UI with Vercel AI SDK streaming (two-pane: chat / live chart)
- [ ] ChartRenderer (Recharts for 6 types, Plotly for heatmap + box)
- [ ] **pgvector query embedding cache**: embed question → cosine search ai_query_cache; cache hits return without LLM call
- [ ] Suggested follow-ups; confidence badge on low-confidence answers
- [ ] Conversation history per dataset
- [ ] Monaco-based SQL editor (`/datasets/{id}/sql`)
- [ ] Query history sidebar; pin-to-dashboard button
- [ ] Frontend tests for ChartRenderer + ChatPanel

### Week 7 — Dashboards
- [ ] dnd-kit canvas (12-col grid); widget types: chart, KPI card, text, filter
- [ ] Drag pinned queries onto canvas → chart widget
- [ ] Auto-save layout on drag end (debounced 500ms)
- [ ] `/dashboards` CRUD; public share slug (`/d/{slug}`)
- [ ] Server-rendered public dashboard page (no auth)
- [ ] Max-dashboard limit per plan enforced

### Week 8 — PDF Reports + Billing
- [ ] PDF service: Jinja2 template + kaleido (Plotly PNG) + WeasyPrint
- [ ] Celery report worker; `reports` table; `/reports`, `/reports/{job_id}`
- [ ] Executive summary via Gemini Pro (long-context)
- [ ] Stripe Checkout + customer portal + webhook (subscription + invoice events)
- [ ] **Usage-based metering**: monthly_usage atomic increment (SELECT FOR UPDATE); overage billed via Stripe metered usage
- [ ] Usage meter UI; UpgradePrompt component everywhere a limit is hit
- [ ] 3-day grace period before access restriction

### Week 9 — Insights Agent + MCP Server
- [ ] Celery Beat schedule per dataset cadence (hourly/daily/weekly)
- [ ] `insights_worker.py`: forecast (Claude as forecaster), Mann-Kendall trend test, anomaly flag, narrative generation
- [ ] `insights` table + `/insights` endpoints + dismiss/snooze/run
- [ ] Insights Feed UI (left-rail badge + slide-over panel)
- [ ] Email digest template (Resend) — daily batched send for users opted in
- [ ] Slack webhook integration (per user, Business tier)
- [ ] **MCP server**: `mcp` Python SDK, streamable HTTP transport mounted at `/mcp`
- [ ] MCP tools: list_workspaces, list_datasets, get_dataset_schema, get_dataset_metrics, query_dataset, run_sql, get_insights, get_kpis
- [ ] `api_keys` CRUD + Settings page with plaintext-shown-once flow
- [ ] Connection-recipe docs page for Claude Desktop / Cursor / Python

### Week 10 — Tests, Security, Demo Mode, Launch
- [ ] Backend test coverage ≥ 70% on services (cleaning, EDA, KPI, AI providers, query, usage)
- [ ] Mock Gemini (and Claude in Profile A) in tests (no live API calls in CI)
- [ ] Frontend tests for ChartRenderer, DataTable, FileUpload, ChatPanel, UpgradePrompt
- [ ] Security pass: every endpoint authenticated except `/auth/*`, `/billing/webhook`, `/d/{slug}`, `/mcp` (key-auth), `/demo/*`, `/internal/cron/*` (HMAC-auth)
- [ ] sqlparse fuzz test (comment injection, multi-statement attempts, quoted identifiers)
- [ ] Magic-byte file validation enforced
- [ ] **Public demo mode** at `/demo`: 2–3 preloaded datasets, per-IP rate limit, conversion CTA
- [ ] Sentry + PostHog wired (key events: dataset_connected, ai_query_sent, dashboard_created, pdf_exported, plan_upgraded, signup, mcp_tool_called, insight_delivered)
- [ ] Resend email setup (welcome, billing, daily insight digest)
- [ ] Landing page with screenshots + 2-min Loom demo + "Try the demo (no signup)" CTA
- [ ] Onboarding wizard (3-step: connect → preview → first insight)
- [ ] Privacy policy + Terms of service
- [ ] Load testing (locust) + p95 budgets verified
- [ ] README + architecture diagram + API docs (FastAPI /docs)

**Deploy step — pick ONE profile:**

**Profile A (production, CC required) — full v3.0 stack:**
- [ ] Vercel (frontend) + Render web + Render worker + Render Celery Beat + Neon (DB) + Upstash (Redis) + AWS S3 + Stripe live mode
- [ ] Custom domain `app.insightflow.ai` + `api.insightflow.ai`

**Profile B (bootstrap, $0, no CC) — v3.1 stack:**
- [ ] Vercel Hobby (frontend) → `*.vercel.app`
- [ ] Render Free Web Service (FastAPI) → `*.onrender.com` — no worker, no Beat
- [ ] Supabase Free (Postgres + pgvector + Storage) OR Neon Free + Cloudflare R2
- [ ] Upstash Free Redis (rate-limiting only — no Celery broker since no Celery)
- [ ] Google AI Studio Gemini API key (free, phone-verified, no CC) → `GOOGLE_GEMINI_API_KEY`
- [ ] GitHub Actions cron workflows for Insights Agent cadences (hourly/daily/weekly POSTs to `/internal/cron/insights/{cadence}`)
- [ ] `BILLING_ENABLED=false` + Stripe webhook short-circuits to 200
- [ ] `WORKER_MODE=in_process` + `SCHEDULER_MODE=github_actions` env vars set on Render
- [ ] Sentry Developer (free) + PostHog Cloud Free
- [ ] Resend Free (3K emails/mo)
- [ ] Apply for **GitHub Student Developer Pack** if eligible — gets free Namecheap `.me` domain (no CC needed for the domain itself)

---

## 19. Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Gemini API costs spike with heavy usage | Medium | High | Per-user query limits on free tier; cache repeated queries (Redis, 1hr TTL); route simple queries to Flash model |
| AI generates wrong SQL (hallucinations) | Medium | High | Validate SQL with EXPLAIN before running; show generated SQL to user; sandbox execution with row limit (1000 rows max) |
| Slow AI response (> 5 seconds) | Medium | High | Stream responses token-by-token; use Flash for simple queries; show loading progress |
| DuckDB OOM on large files | Medium | Medium | Enforce per-tier file size limits; chunk processing for files > 200MB; use Polars for memory efficiency |
| User DB credentials compromised | Low | Critical | Encrypt at rest (AES-256); never log credentials; rotate encryption keys; audit access logs |
| Stripe payment failures | Low | High | Retry webhooks with exponential backoff; 3-day grace period; email alerts to user |
| Low free-to-paid conversion (<3%) | Medium | High | Trigger upgrade prompts at limit moments; email nurture sequence via Resend; limit free tier meaningfully |
| WeasyPrint PDF rendering issues | Medium | Medium | Test with sample reports early; fallback to Puppeteer (headless Chrome) if rendering fails |

---

## 20. Success Metrics

### Acquisition
- Monthly new signups (target: 500/month by Month 3)
- Landing page → signup conversion (target: >8%)

### Activation (First Week)
- % users who connect a data source within 24h (target: >60%)
- % users who run at least 1 AI query in first session (target: >50%)
- Time to first AI insight from signup (target: <5 minutes)

### Retention
- Day-7 retention (target: >30%)
- Day-30 retention (target: >15%)
- Avg AI queries per active user per week

### Revenue
- Free → Paid conversion within 30 days (target: >5%)
- Monthly Recurring Revenue (MRR)
- Churn rate (target: <5%/month)

### Product Quality
- AI query accuracy (thumbs up/down; target: >80% positive)
- EDA completion time (target: <30 seconds)
- p95 API response time (target: <3 seconds)
- PDF generation time (target: <20 seconds)

---

## 21. Portfolio & Resume Value

This project is an extremely strong portfolio piece because it demonstrates full-stack + data + AI skills together — rare in the market.

### Skills Demonstrated

| Skill | Where It Shows |
|---|---|
| SQL + PostgreSQL | Schema design, query engine, connector, migrations |
| ETL Pipeline | Upload → Clean → Store → EDA workflow |
| Python Analytics | Pandas, NumPy, DuckDB data processing |
| AI Integration | Gemini API, NL-to-SQL, prompt engineering |
| Full-Stack Engineering | Next.js frontend + FastAPI backend |
| Dashboarding / BI | Chart builder, KPI cards, interactive dashboards |
| Background Jobs | Celery + Redis async processing |
| Security | Auth, encryption, rate limiting, GDPR |
| Cloud Infrastructure | S3, Docker, CI/CD, Vercel, Render |
| Product Thinking | Freemium model, usage metering, user onboarding |

### Resume Bullet
> "Built a full-stack AI-powered analytics platform enabling users to upload datasets, run automated data cleaning and EDA, generate interactive dashboards, query data using natural language (NL-to-SQL via Google Gemini), and export AI-generated executive reports as PDF. Stack: Next.js, FastAPI, PostgreSQL, DuckDB, Celery, Redis, Stripe."

### What to Include in Your Portfolio
- [ ] Live deployed app (Vercel + Render + Neon)
- [ ] GitHub repository (clean commits, proper README)
- [ ] Architecture diagram (draw.io or Excalidraw)
- [ ] 2-minute Loom demo video
- [ ] Dashboard screenshots (use the included sample CSV datasets)
- [ ] README with setup instructions

---

## 22. Advanced Features (Post-MVP)

> v3.0 note: Snowflake/BigQuery connectors, the semantic layer, the Insights Agent (anomaly + trend push), pgvector-backed RAG analytics, scheduled email digests, and MCP server have all been **promoted into the MVP** (Weeks 4, 5, 6, and 9). The list below is what remains for Month 6+ scale-up.

### Data Engineering Additions
- **Apache Airflow** — orchestrate scheduled data pipeline runs (multi-step refresh, dependency DAGs)
- **dbt integration** — read/write dbt models; OSI-compatible import of dbt semantic-layer YAML into our metrics table
- **Cube import/export** — same for Cube metric definitions
- **Apache Kafka** — real-time data streaming ingestion
- **Iceberg / Delta Lake** — open table format support for lakehouse customers

### Product Additions
- **Investigation chains v2** — full multi-step agentic root-cause analysis (5+ sub-queries, citations)
- **Multi-dataset joins** — combine two data sources in one query (joins declared in metric layer)
- **Collaborative comments + @-mentions** on charts and dashboards
- **Dashboard embedding SDK** (iframe + React component) for B2B customers
- **Mobile app** (React Native) — chat + insights feed only, no dashboard editor
- **White-label mode** for B2B resellers
- **A2A (agent-to-agent) protocol** support — once MCP roadmap ships agent-to-agent transport (2026)
- **Voice query** — Whisper STT → AI chat → TTS response (driving / mobile use cases)

### Infrastructure Scale-up
- Split modular monolith → microservices (AI Service, ETL Service, Dashboard Service)
- **MotherDuck** — managed DuckDB cloud for Business-tier customers with multi-GB datasets
- AWS ECS/Fargate for auto-scaling backend
- CloudFront CDN for global dashboard loading
- Dedicated EU region for GDPR data residency
- **MCP gateway** — once the 2026 MCP enterprise-readiness spec lands (audit trails, SSO, governance), expose centralized governance UI for org admins

---

## 23. Open Questions

These items need decisions before or during development. v3.0 resolves the previous open list and surfaces a few new ones from the enhancement scope.

### Resolved in v3.0
- ~~Model routing~~ → **DECIDED:** Claude Sonnet 4.6 default for NL→SQL; Gemini Pro for long-context summaries; Gemini Flash for short trivial queries. See §10 model routing.
- ~~Demo mode~~ → **DECIDED:** Yes, ship in Week 10 at `/demo` with per-IP rate limit.
- ~~Multi-tenancy S3 isolation~~ → **DECIDED:** workspace-id prefix on all S3 keys.
- ~~Mobile-first~~ → **DECIDED:** Desktop-first for MVP; chat + insights feed responsive down to 375px. Full mobile app is Month 6+ via React Native (see §22).
- ~~PDF library~~ → **DECIDED:** WeasyPrint primary; Puppeteer fallback retained as risk mitigation in §19.

### Still open
1. **Embedding model**: `text-embedding-3-small` (OpenAI, 1536d, cheap) vs `text-embedding-004` (Google, 768d, already in our Google billing). Recommend the OpenAI model for accuracy on short queries; revisit if costs spike.
2. **Insights Agent cost ceiling**: forecast calls run per watched column per cadence — could balloon on Business tier with 100+ datasets. Need a per-workspace ceiling and a smart-sampling heuristic (only flag columns that have changed materially since last run).
3. **MCP key auth — per-key vs per-tool scoping**: should an API key be able to limit which MCP tools it can call (e.g., read-only key that can't call `run_sql`)? Recommend: ship with a single `read`/`write` scope and add tool-level scopes once we see usage patterns.
4. **Data residency**: MVP on Render/Neon US region. Is an EU region needed at launch for GDPR customers, or can we delay to Month 4 once we have ≥ 10 paying EU users?
5. **OSI / dbt-semantic-layer import format**: dbt's MetricFlow YAML, Cube's `.js`, and OSI's draft YAML are converging but not identical. Pick one canonical import format for MVP or wait until OSI 1.0?
6. **Pricing on overage**: $0.02/query covers our LLM cost at current Anthropic + Gemini prices. Should we surface a hard cap (e.g., "stop at $100 overage") to prevent bill shock, or trust Stripe's spending alerts?
7. **Trademark**: "InsightFlow AI" needs USPTO + EUIPO search before logo and marketing investment.

---

*Document maintained by: Product Team*
*v3.0 changes: integrated semantic / metric layer, multi-provider AI (Claude + Gemini), pgvector query cache, sqlparse AST safety, Insights Agent, MCP server, demo mode, Polars cleaning, Snowflake/BigQuery connectors, usage-based pricing*
*Last updated: May 2026*
*Next action: Begin Week 1 — project scaffolding against §18*
