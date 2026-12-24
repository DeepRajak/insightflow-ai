# Guides for common changes

Each folder holds one `SKILL.md`: the steps, the patterns and the easy mistakes of one common change, with a checklist at the
end. They read as normal documents. [Claude Code](https://claude.com/claude-code) also picks the right one by itself, or when
you type its name after a slash.

| Guide | When to use it |
|---|---|
| [insightflow-architecture](insightflow-architecture/SKILL.md) | First visit, or when you do not know where something belongs |
| [add-api-endpoint](add-api-endpoint/SKILL.md) | A new route: request model, service, route, tests |
| [add-connector](add-connector/SKILL.md) | A new data source, such as Snowflake or BigQuery |
| [add-frontend-page](add-frontend-page/SKILL.md) | A new page, public or behind an account |
| [add-chart-type](add-chart-type/SKILL.md) | A new form of chart, or a change to which one is chosen |
| [debug-eda-failure](debug-eda-failure/SKILL.md) | A dataset that does not finish loading |

To add one, make a folder with a `SKILL.md`. Claude Code reads the `description` at the top to decide when it applies.
