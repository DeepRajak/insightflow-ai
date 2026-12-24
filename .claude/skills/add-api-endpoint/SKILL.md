---
name: add-api-endpoint
description: Use when adding a new FastAPI route to InsightFlow AI's backend, including new GET/POST/PUT/PATCH/DELETE endpoints under /api/*, new resources (e.g. "add an endpoint for alerts", "let people archive a goal"), or extending an existing router. Covers the request model, service, route, roles, rate limits, activity log, client method and tests used throughout apps/backend.
---

# Add a FastAPI endpoint to InsightFlow

`app/api/goals.py` is a short, complete example of every rule here. Read it first.

## 1. Decide first

```
METHOD AND PATH:  [POST /goals]
WHAT IT LETS SOMEONE DO:  [one sentence]
WHO MAY:          [anyone | signed in | viewer | editor | admin | owner | another assistant with an API key | cron with a signature]
WHAT IT RETURNS:  [and what the page shows when it fails]
WHAT IT COSTS:    [does it load a dataset, call the AI, send something? then it needs a limit]
LOGGED:           [would someone ask later who did this?]
```

## 2. Files, in order

### A. The request model

Put a limit on every field: `Field(max_length=...)`, `gt`, `lt`, `Literal[...]`. Small models live in the route file, shared
ones in `app/schemas/`. The message of a validation error reaches the person, so write it as a sentence. Never put a value
the person sent into it.

### B. The service, in `app/services/<resource>_service.py`

The work happens here. It takes `db: AsyncSession` and plain values, and raises its own errors, whose text is a
sentence people can read. The route turns them into a status code.

### C. The route, in `app/api/<resource>.py`

```python
@router.post("/goals", status_code=201)
async def create_goal(
    payload: GoalCreate,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ds = await ready_dataset(db, payload.dataset_id, workspace)
    ...
    db.add(goal)
    audit.record(db, workspace.id, user, "goal.created", name)
    await db.commit()
    return goal_service.as_dict(goal, ds.name)
```

- **Role.** `get_current_workspace` lets a viewer read, and asks for an editor on every other method.
  `get_workspace_to_ask` is for a POST that changes nothing the team relies on, such as a question. `require_admin` is for
  people, deliveries and the activity log. For anything else use `get_access` and `access.need("admin")`.
- **Every id is checked against the workspace,** also ids inside the body. Someone else's id answers 404, the same as one
  that does not exist.
- **A dataset** comes from `ready_dataset(db, id, workspace)` in `api/common.py`. It answers 409 while the data is loading.
- **A time** from the request goes through `in_utc` from the same file.
- **Codes:** 201 made, 202 queued, 400 cannot be done, 404 not here, 409 not now, 503 the data or the AI is not available.
- **Slow work** goes to `BackgroundTasks`. Loading a whole dataset happens inside `async with heavy_work():`, never nested.
  Work that can take minutes waits its turn in a `Lane` (`app/utils/lane.py`), with a `MAX_OPEN` per workspace. Its row must
  also be closed by `services/recovery.py` after a restart.
- **Blocking calls** (storage, PDFs, passwords, drivers) never run on the event loop. Use `asyncio.to_thread`.

### D. The router

Add it to `app/api/router.py`. `auth`, `datasets` (`/sources`) and `queries` get their prefix there, the others set their
own. Pages for people without an account go on a `public_router`.

### E. A limit

```python
from app.middleware.rate_limit import limiter

@router.post("/goals")
@limiter.limit("10/minute")
async def create_goal(request: Request, payload: GoalCreate, ...):
```

- The function needs a parameter called `request: Request`.
- **A file that uses `@limiter.limit` must not have `from __future__ import annotations`.** With it, the body is read as a
  query parameter and every call answers 422.
- Limits are counted in memory, per person when signed in and per address when not. Every visitor also has 300 a minute
  over all routes. In use today: questions 30 a minute, SQL 120, uploads and connections 10, "read again" 6, documents 6,
  investigations 10, reports 10, public pages 60, MCP 120.
- AI calls are counted again in `services/ai/budget.py`, in one place. Never call a provider directly: use
  `complete_with_failover`, and send data to it only through `services/privacy.py`.

### F. The activity log

`audit.record(db, workspace.id, user, "goal.created", target, detail=...)` before the commit. Add the action and its words
to `ACTIONS` in `services/audit.py`. An action that is not listed raises an error.

### G. The client

One typed method in `apps/frontend/lib/api.ts`. Components never call `fetch`.

### H. Tests, in `tests/test_api/test_<resource>.py`

```python
async def test_set_a_goal(client, shop):
    res = await client.post("/api/goals", json={"dataset_id": str(shop.id), "metric": "revenue", "grain": "month", "target": 50000})
    assert res.status_code == 201, res.text

async def test_goals_need_an_account(anon_client):
    assert (await anon_client.get("/api/goals")).status_code == 401
```

Fixtures in `tests/conftest.py`: `client` (signed in), `authed_client` (client and token), `anon_client`, `db`,
`test_user`, `load` (a frame becomes a dataset), `shop` (the sample shop, loaded), `fake_ai` (scripted answers). No test
reaches a real model.

`tests/test_api/test_team.py` reads the list of routes and tries every one that writes as a viewer. If a viewer may use
yours, add it to `VIEWER_MAY` there and say why.

## 3. Check

```
[ ] Works for the right person, 401 without an account, 403 for a viewer, 404 for another workspace's id
[ ] Every field has a limit, and every error is a sentence that says what to do
[ ] A limit, if it loads data, calls the AI or sends something
[ ] Logged, if someone could ask about it later
[ ] The path has no slash at the end: use "" and not "/", because a redirect breaks calls from the website
[ ] .venv/Scripts/python.exe -m pytest -n 2 and ruff check app tests scripts are clean in apps/backend
```
