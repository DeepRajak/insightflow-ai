# InsightFlow: product direction and roadmap

_Last updated 24 December 2026. What is wrong with each page, and what was done about it, is in the
[review](REVIEW.md)._

## The decision

**InsightFlow is the analyst that shows its receipts.** It watches your numbers, investigates
what changed, tries to prove itself wrong, and only then writes it up. Every figure it prints
links to the query that produced it.

### Why change direction

"Upload a CSV, ask in English, get a chart" is no longer a product. General assistants do it for
free. What they do not do is remember your definitions, watch your data while you are away, or prove a number.

| Already a commodity | Where products still fail | What we build on |
|---|---|---|
| Chat over a CSV | People do not trust the number | Evidence engine: figures checked against results |
| Text-to-SQL | It guesses what "revenue" means | Semantic layer, business rules, verified answers |
| Auto charts and summaries | They say *what*, not *why* | Investigations with driver decomposition |
| Threshold alerts | Noise, and no explanation | Watch: finds the change and explains it |
| Dashboards nobody opens | You have to go and look | The Brief: a front page that comes to you |
| Closed BI tools | Agents cannot use them | A real MCP server that returns receipts |

### Who it is for

Small teams with real numbers and no data team: founders, ops and growth leads. Large vendors
ship agentic root-cause analysis for companies that already have a governed warehouse. This
audience has a spreadsheet, a Postgres table, and a question.

### Principles

1. **Arithmetic is done by SQL, never by the model.** The model plans and writes; DuckDB counts.
2. **No unsupported figure is published.** If a sentence cites a number that is not in the
   results, it is rewritten or replaced.
3. **"Accounts for", not "caused".** Decomposition shows where a change sits, not why people acted.
4. **Argue against yourself.** Every investigation runs checks that could overturn it.
5. **Works without the model.** If the AI provider is down, the investigation still completes.

## What the first audit found, all fixed

| Problem | Effect |
|---|---|
| Queries ran on the raw file while the AI saw the cleaned schema | Any file with "Order Date" style headers failed; dates were text |
| The AI wrote its "insight" before the SQL ran | Findings were guesses about data it had not seen |
| "Confidence" was the model rating itself | The badge meant nothing |
| Missing values were filled with the median | Totals silently changed |
| One numeric value could turn a text column into numbers | Categories were destroyed |
| `SELECT * FROM read_text(...)` passed the SQL check | Users could read files on the server |
| Alerts looked at the last *row*, not the last *period* | Order IDs were reported as "rising trends" |
| The answer cache ignored the conversation | Follow-up questions could return the wrong answer |
| Snooze hid an insight permanently | Alerts were lost |
| The "MCP server" was plain REST | No MCP client could connect |
| `gemini-2.5-flash` was retired on 1 December 2026 | Calls were silently rerouted to another model |
| Auth tests crashed, and CI ignored it (`pytest \|\| true`) | Broken builds looked green |

## Roadmap

### Done: trust and investigation
- [x] Truth foundation: one cleaned table everywhere, no invented values, sandboxed DuckDB
- [x] Evidence engine: number checking, computed trust grade, SQL self-repair
- [x] Investigations: scope, decompose, drill down, challenge, write up
- [x] Watch: period-aware monitoring that arrives with the likely drivers
- [x] The Brief: a daily front page
- [x] Learning loop: verified answers and business rules feed every later question
- [x] MCP server that current and older clients can connect to
- [x] New landing page and app motion (three.js, parallax, scroll-driven)

### Done: ready for a team
Chosen from what other data products shipped in 2026, and kept only if it fits "shows its receipts".

- [x] Goals with pace: a forecast, how far off that method has been, and what it would take
- [x] Data guard: every reload is compared with the last one, including totals that were restated
- [x] The Brief delivered by email, Slack or signed webhook
- [x] Investigations shared by a link that expires and can be revoked
- [x] Sensitive columns kept from the AI, with a page showing exactly what it is told
- [x] Team roles, invites and an activity log

| What the market is doing | Our version, and why |
|---|---|
| [Goals on metrics](https://help.tableau.com/current/online/en-us/pulse_goals.htm) say whether you are on pace | The forecast states its own past error, and gives "not enough history" when it has none |
| [Data observability](https://atlan.com/know/data-observability-tools/) checks freshness, volume, schema and distribution | The same checks without a warehouse, plus one that is easy to miss: did last month's total change after we reported it? |
| [Digests](https://help.tableau.com/current/online/en-us/pulse_intro.htm) by email and Slack | Sent only when something is new, so it keeps being read |
| [Masking before the prompt](https://mlflow.org/articles/enterprise-llm-controls/), access control, audit trail | The AI works on a copy with stand-ins, so there is no value to leak. You can read what it was sent |

### Done: can you trust it?
Three features, each kept because it makes a number easier to trust.

- [x] Check a document: every figure is blanked out before the AI sees the text, so it cannot be steered by it
- [x] "Would another analyst agree?": the same change worked out in every other reasonable way that gives a different sum
- [x] Accuracy measured on known answers, published with its misses, and a live test open to anyone

Measuring it paid off at once. The engine was blaming whichever segment wobbled most, so it now compares each
segment with its own history. The document checker called some correct falls wrong, so the code now takes the
difference and not the model. The run also showed DuckDB 1.1.3 crashing the process, so it moved to 1.4.5.

Considered and dropped, because they add screens and no trust: a decision diary, what-if sliders, sealed findings
and a browser-only mode.

### Done: every page reviewed
AI agents went through every page, each on its own, then the findings were fixed. The aim was to make what exists hold
up for a stranger, on a small free server.

- [x] A finished investigation anyone can read without an account, at `/example`
- [x] Account basics: reset or change a password, change a name, delete an account, sessions that really end
- [x] "Watches your numbers" made true: connected sources are read again, and one that stops says why
- [x] Dashboards and shared links on current data, with its date, the queries if you want, and an end date
- [x] An investigation as a PDF
- [x] "Ask" as its own page, with a conversation that survives leaving it
- [x] Limits on size, attempts and AI calls, so one person or one file cannot stop the site for the rest
- [x] One saved clean copy of each dataset, so every answer and every receipt comes from the same load
- [x] Work cut off by a restart is marked as stopped and can be started again
- [x] Lighter pages: a small SQL editor, a table of our own, 3D that waits, 18 packages in place of 37

Removed: the billing page, the dashboard filter and date widgets that did nothing, and typing
a figure in by hand.

### Done: fewer parts, and only true claims
A second, harsher look: does each part earn its place, and is each sentence true? Both answers were sometimes no.

- [x] "What did it turn out to be?": an investigation keeps its ending, and the next one of the same place shows it
- [x] Findings end when newer data arrives, and carry the day they were found
- [x] A query under every large figure on the Brief and on dashboards
- [x] A goal in trouble leads to where it falls short
- [x] A web address may return CSV, so a published Google Sheet can be read again and again
- [x] Every claim on the public pages checked by running the code. The wrong ones are listed in the [review](REVIEW.md)

Removed: the reports page, the PDF of a dataset, the bell, the second question page, "saved" answers, and a third of the
landing page.

### Done: an attempt to break it
A third look, as a statistician and as an attacker. What it found is in the [review](REVIEW.md#the-second-look-1-january-2027).

- [x] One search for the place that changed, used by the Brief and by every investigation, with the number of places compared
  taken into account
- [x] Checks for a renamed segment, a feed that stopped, two currencies, a change of mix, and an extra weekend
- [x] An investigation of real public data with a known event, at `/example/chicago`
- [x] A demo in one click, without an account
- [x] Scheduled checks by the server itself, while it is awake
- [x] Limits on what one query, one file and one account can take
- [x] A policy that limits where a page can send anything
- [x] Migrations and API tests on Postgres in CI

### Next, in this order
1. Use it on real numbers for two weeks, and have three people who did not make it try it
2. The same hidden changes given to a general assistant, and the comparison published, also if it wins
3. Move the session out of reach of scripts, and ask people to confirm their address
4. Questions across two tables in one workspace

The reasons are at the end of the [review](REVIEW.md#what-to-do-next-in-this-order).

### Later
- Warehouse connectors: BigQuery, Snowflake. They need more memory than the free server has
- Filters on a dashboard that change every query on it, and the record behind each one
- Act on a finding (create a ticket, draft a message), always with approval
- Metric trees: how measures feed each other
- Row-level security, so people see only their region or team
- Approvals for metric definitions
- Single sign-on (SAML, SCIM), when a team asks for it

### Left out on purpose
- **Chat inside Slack or Teams.** The MCP server already lets assistants there ask questions.
- **Autonomous agents that change things.** Trust in the numbers comes first.
- **Paid plans.** It is free.

## How we will know it works

| Measure | Target |
|---|---|
| Published figures traceable to a result | 100% |
| Questions answered without a SQL error | > 95% |
| Alerts opened rather than dismissed | > 50% |
| People returning to the Brief weekly | > 40% |

These are targets, not results. Nothing here has been measured with users yet. What has been measured, on made-up
data, is in the [README](../README.md#how-often-is-it-right).
