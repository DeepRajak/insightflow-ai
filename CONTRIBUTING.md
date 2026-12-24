# Contributing

Bug reports and small, focused pull requests are welcome. For something larger, open an issue first so we can agree on it.

## Set up

Follow [Run it](README.md#run-it). You need Python 3.12 and Node 22. No cloud account and no AI key are needed.

## Before you open a pull request

```powershell
cd apps/backend
.venv/Scripts/python.exe -m ruff check app tests scripts
.venv/Scripts/python.exe -m pytest -q
```

```powershell
cd apps/frontend
npm run typecheck
npm run lint
```

GitHub runs the same checks, and a first visit in a real browser.

## Rules that keep the product honest

1. **SQL does the arithmetic.** A model may write a query or a sentence, never a sum.
2. **No figure without its source.** If it is not in a result, it is not shown.
3. **Say "accounts for", never "caused".**
4. **Nothing reaches a model except through `services/privacy.py`.**
5. **It must still work when no model answers.**
6. **Memory is tight.** Anything that loads a whole dataset goes through `heavy_work()`.

If you change the engine, a prompt or a model, run `scripts/measure_accuracy.py` and say what moved, also when it got worse.

## Where things are

[Architecture](docs/ARCHITECTURE.md) explains the parts. [`.claude/skills`](.claude/skills/README.md) has a short guide with a
checklist for each common change: a route, a page, a chart, a connector. Pages follow the [design rules](docs/DESIGN.md).
