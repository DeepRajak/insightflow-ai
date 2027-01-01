# Architecture

InsightFlow finds what changed in a table of business data, tests the finding, and links every figure to its query.
This page explains how, for someone who wants to read or change the code.

- [The parts](#the-parts)
- [What happens to a file](#what-happens-to-a-file)
- [What happens in an investigation](#what-happens-in-an-investigation)
- [What happens to a question](#what-happens-to-a-question)
- [What happens to a report](#what-happens-to-a-report)
- [Tables](#tables)
- [Security and privacy](#security-and-privacy)
- [Limits of a small server](#limits-of-a-small-server)
- [Decisions, and what each one costs](#decisions-and-what-each-one-costs)

## The parts

```mermaid
flowchart TB
  subgraph Browser
    site[Next.js site<br/>pages, charts, 3D]
  end
  subgraph Server[API, one FastAPI process]
    routes[api/<br/>who may do it]
    services[services/<br/>the work]
    lanes[Queues for long jobs]
    duck[DuckDB<br/>one locked database per dataset]
  end
  site -->|JSON over HTTPS| routes --> services
  assistant[Claude, Cursor and others] -->|MCP| routes
  clock[Its own clock, while it is awake] --> lanes
  cron[A scheduler outside, optional] -->|signed request| routes
  services --> lanes --> duck
  services --> duck
  services --> pg[(Postgres)]
  services --> store[(File storage<br/>S3 or a folder)]
  services --> redis[(Redis, optional)]
  services --> llm[Gemini or Claude]
  services --> out[Email, Slack, webhook]
```

| Folder | What is in it |
|---|---|
| `apps/backend/app/api` | One file per resource. Checks who may do it, then calls a service |
| `apps/backend/app/services` | The work. `investigation/`, `documents/`, `ai/` and `connectors/` are the larger parts |
| `apps/backend/app/models`, `schemas` | Tables, and the shapes of requests and answers |
| `apps/backend/app/workers` | Work that goes on after the response, in the same process |
| `apps/frontend/app` | Pages. `(app)` needs an account, `(auth)` is sign-in, the rest is public |
| `apps/frontend/components`, `hooks`, `lib` | Pieces of pages, all queries to the API, and the one client that makes them |

## What happens to a file

1. The size and the number of cells are checked before anything is unpacked.
2. Polars reads it. Dates, amounts with currency signs and percentages become real types. Missing values stay missing:
   filling them in would change totals without telling anyone.
3. Columns that look like names, emails, phone numbers or card numbers are marked private. A person can change the mark.
4. The cleaned rows are saved as one Parquet file. Every later answer comes from that file, so a receipt always matches
   what was queried.
5. A profile is stored: which columns are measures, which are ways to split them, and which is the date.
6. A snapshot is compared with the last load. A renamed column, half the rows missing or a finished month whose total
   changed is reported.

Code: `services/pipeline.py`, `etl_service.py`, `cleaning_service.py`, `privacy.py`, `data_guard.py`.

## What happens in an investigation

```mermaid
flowchart LR
  a[Pick measure<br/>and period] --> b[Measure the change]
  b --> c[Hold every place against<br/>its own earlier periods]
  c --> d[Name the place that is<br/>furthest from its usual line]
  d --> e[Run checks that<br/>could overturn it]
  e --> f[Grade]
  f --> g[Write it by rule,<br/>AI may add two sentences]
```

No model decides anything here. The engine writes SQL, DuckDB runs it, and each result is kept beside its query.
The same file gives the same finding every time.

**How it finds the place.** A place is the total, one segment (West) or a pair (West / Trail Pack). One query with
`GROUPING SETS` adds up all of them for the period and up to 26 before it. Each place gets a straight line through its own
past, and the question is how far the new period lies from that line, counted in the usual distances. Three rules follow:

- **The more places are compared, the further one has to be.** Among 200 places, one is always oddly high by luck.
- **The widest place that explains it wins.** If all of West fell, it says West, and not one product in it.
- **Odd earlier periods are set aside,** so last Christmas does not make everything after it look normal.

It replaced a simpler method that followed the largest change from column to column. That one missed a product that
collapsed inside a region that rose, because the region looked fine. Code: `services/investigation/places.py`.

| Check | What it guards against |
|---|---|
| Is this just normal movement? | Calling ordinary noise a finding |
| Is the segment outside its own normal range? | Blaming a segment that always swings |
| Is the period finished? | Comparing half a month with a whole one |
| Is any data missing? | A fall that is only a gap in the file |
| Are the periods the same length? | 31 days against 28 |
| Is one record responsible? | One very large order |
| Was a segment renamed, or did it stop sending? | Calling a label or a missing file a collapse |
| Is it the mix, or are there two currencies? | An average that moved only because its parts changed size. Sums that mean nothing |
| Were the weekdays the same? | A month with one more Sunday |
| Did recording get worse? | A column that went blank |
| Would another analyst agree? | A result that needs one particular choice to hold |
| Does this happen every year? | A season, when there is enough history to tell |

The words are chosen with care. A segment "accounts for" part of a change, which is arithmetic. The data cannot show what
caused it.

Code: `services/investigation/`. Start with `Investigator.investigate` in `engine.py`.

## What happens to a question

```mermaid
sequenceDiagram
  participant P as Person
  participant A as API
  participant M as Model
  participant D as DuckDB
  P->>A: How much did we sell last month?
  A->>M: Question, columns, definitions, finished periods
  M-->>A: SQL
  A->>A: One read-only statement?
  A->>D: Run it, with a memory and a time limit
  D-->>A: Rows
  Note over A,M: A query that fails goes back to the model, twice at most
  A->>A: Word it by rule, or ask the model to
  A->>A: Is every figure in the sentence in the rows?
  A-->>P: Answer, chart, query and what was checked
```

- The model never does the sum. It writes SQL, and the sentence is written after the rows came back.
- A sentence with a figure that cannot be found in the rows is dropped, and a plain one takes its place.
- Code works out "last month" and "this quarter" and tells the model. Left to itself, it took an unfinished month.
- The grade beside an answer comes from these checks. The model is not asked how sure it is.

Code: `services/ai/service.py`, `sql_safety.py`, `periods.py`, `services/evidence.py`.

## What happens to a report

Ask a model "is 12.6% right?" and it tends to agree. So each figure is blanked out: "Revenue fell [F1 percent]". The model
says what belongs in the blank and writes a query. Code runs it and compares the result with what was written, as
precisely as it was written. If only a second reading of the sentence fits, the verdict is "depends".

Code: `services/documents/`.

## Tables

| Group | Tables |
|---|---|
| People | `users`, `workspaces`, `workspace_members`, `workspace_invites`, `api_keys` |
| Data | `datasets`, `dataset_snapshots`, `metrics` (definitions of measures) |
| Findings | `insights`, `investigations`, `queries`, `document_checks`, `goals` |
| Output | `dashboards`, `reports` (PDF files), `share_links`, `delivery_channels` |
| Record | `audit_events` |

The rows people upload are not in Postgres. They are in file storage, and DuckDB reads them. Changes to tables are Alembic
migrations in `apps/backend/app/database/migrations/versions`.

## Security and privacy

| Risk | What stands against it |
|---|---|
| SQL from a model or a visitor does harm | It must be one read-only statement. It then runs in a database with one table, no files, no network, locked settings, and limits on memory and time. Functions that can make a huge value out of a small one weigh the result before they make it (`services/query_limits.py`) |
| One visitor takes the server down | One query at a time for a workspace and three in all, a size limit on what a file unpacks to, and quotas on datasets, keys and demos |
| Someone opens the demo to send spam or use up the AI | A demo cannot send, share or connect anything, gets few AI calls, and is deleted after a day (`services/guest_service.py`) |
| A script on the page sends a session away | A content policy: requests, pictures and forms only reach the site, its API and Google's sign-in |
| Private values reach an AI company | The model works on a copy where they are replaced by stand-ins. There is nothing in the copy to leak |
| Someone reads another team's data | Every route is tied to a workspace and a role. A test tries every route that changes something |
| A connection to an internal address | Private and local addresses are refused |
| Stolen database passwords | Stored encrypted (Fernet) |
| Guessed passwords | bcrypt, and a limit on attempts for each address |
| A forged schedule call | Signed with HMAC, good for ten minutes, accepted once |
| A shared link that lives for ever | Ends after 30 days unless someone chooses otherwise, and can be closed |

Not solved yet: sessions are kept in `localStorage`, and the content policy has to allow inline scripts, so a script that
gets into a page could still act there. New accounts can be used before they confirm their address, with fewer AI calls. See the [review](REVIEW.md#what-is-still-weak).

## Limits of a small server

The API is made for a free server: 512 MB of memory, a tenth of a processor, and it sleeps when nobody uses it.

- **One process.** Running jobs, rate limits and the clean-up at start-up live in it. A second one would break them.
- **One heavy job at a time** (`utils/heavy.py`). Reading a file takes several times its size in memory.
- **Queues** (`utils/lane.py`) for investigations, report checks and PDFs, with a limit per workspace.
- **Work that a restart cut off** is marked as stopped at the next start, with a button to try again (`services/recovery.py`).
- **AI calls are counted** per minute, per workspace and per day. When they run out, answers are written by rule.

## Decisions, and what each one costs

| Decision | Why | What it costs |
|---|---|---|
| Fixed code finds changes, not a model | Same answer every time, can be tested, works without a key | It only finds the kinds of change it was built for |
| DuckDB in the process, not queries on Postgres | Fast on whole columns, and easy to lock down | Each open dataset takes memory |
| One cleaned Parquet file per load | Answer and receipt always come from the same rows | A connected source is as fresh as its last load |
| Background work in the web process, not Celery | One free server, nothing else to run | A restart ends a job, and it starts again from the beginning |
| No LangChain or agent framework | Two or three known calls, each checked by code | We write our own retries and failover |
| Plain three.js | Smaller, and one scene does not need a framework | More code for that scene |
| An accuracy test with planted changes | The only way to know the right answer | Made-up shops are easier than real data |
