# InsightFlow AI — Project Skills

This project ships with **6 Claude Code skills** in `.claude/skills/` that codify the conventions in `MASTER_IMPLEMENTATION_DIRECTIVE.md`. Each skill embeds the file patterns, gotchas, and review checklist for one common task — so future work follows the same shape as what's already shipped.

Skills are **model-invoked** (Claude will pick the right one when your request matches) or **user-invoked** by typing `/<skill-name>` in Claude Code.

## Available skills

| Skill | When to use | Invoke with |
|---|---|---|
| **[insightflow-architecture](.claude/skills/insightflow-architecture/SKILL.md)** | First touch on this repo, or when you need a refresher on stack/profile/folder conventions | Auto on any task that touches multiple files |
| **[add-api-endpoint](.claude/skills/add-api-endpoint/SKILL.md)** | Adding a new FastAPI route (schema → service → router → tests) | `/add-api-endpoint` or "add an endpoint that…" |
| **[add-connector](.claude/skills/add-connector/SKILL.md)** | Adding a new data-source connector (Snowflake, BigQuery, S3, GDrive, etc.) | `/add-connector` or "add a snowflake connector" |
| **[add-frontend-page](.claude/skills/add-frontend-page/SKILL.md)** | Creating a new Next.js page under `app/(app)/` with the editorial styling + auth gating | `/add-frontend-page` or "add a page for…" |
| **[add-chart-type](.claude/skills/add-chart-type/SKILL.md)** | Wiring a new visualization into `ChartRenderer` (Recharts or Plotly) | `/add-chart-type` |
| **[debug-eda-failure](.claude/skills/debug-eda-failure/SKILL.md)** | Triaging an EDA pipeline stuck at "pending" or showing "Analysis failed" | `/debug-eda-failure` |

## How skills work (Claude Code)

- Each skill is `<.claude/skills>/<name>/SKILL.md` with YAML frontmatter (`name`, `description`)
- The `description` is what Claude reads to decide if a skill applies to your request
- Skill bodies give Claude the **exact pattern** to follow, plus a checklist before declaring "done"
- They keep code consistent across sessions — no more drift between what Phase 2 looks like vs. Phase 5

## Conventions encoded in these skills

All skills assume:

1. **Profile B (bootstrap)** is the current deployment. Profile A items are flagged but not built.
2. **PDRC loop** — Plan → Decide → Run → Check (from Directive §1.1). Every skill ends with a CHECK block.
3. **Modular monolith** — services contain business logic; API files are thin; workers expose `_impl` async functions callable from both Celery and `BackgroundTasks`.
4. **Workspace isolation** — every read/write checks `workspace_id` via `get_current_workspace` dependency.
5. **No bare `except`** — only narrow exceptions, and only where the recovery path is intentional (cleaning per-column, S3 delete on tombstone, etc.).
6. **Pydantic v2** schemas for every request/response. No raw dicts in route signatures.

## Editing or extending the skills

Edit the `SKILL.md` directly. The frontmatter `description` field is what governs auto-invocation — make it match the kinds of phrases a future you would say.

To add a new skill: `mkdir .claude/skills/my-skill && touch .claude/skills/my-skill/SKILL.md`, then add it to this index.
