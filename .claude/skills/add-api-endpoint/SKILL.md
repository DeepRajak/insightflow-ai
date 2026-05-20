---
name: add-api-endpoint
description: Use when adding a new FastAPI route to InsightFlow AI's backend — including new GET/POST/PUT/DELETE endpoints under /api/*, new resources (e.g. "add an endpoint for reports", "add a snooze endpoint to insights"), or extending an existing router. Encodes the schema → service → router → mount → test pattern, workspace gating, rate limiting, and Pydantic conventions used throughout apps/backend.
---

# Add a FastAPI endpoint to InsightFlow

Follow this pattern for EVERY new route. It mirrors what `auth.py`, `datasets.py`, `metrics.py`, etc. already do.

## 1. Plan first

Answer these out loud before writing:

```
RESOURCE: [users | datasets | queries | dashboards | metrics | insights | reports | ...]
METHOD + PATH: [POST /sources/{id}/refresh — for example]
PURPOSE: [one sentence — what this lets the user do]
AUTH: [authenticated user only | public no-auth | API-key (MCP) | HMAC (cron)]
WORKSPACE-SCOPED: [yes (almost always) | no — explain why]
PROFILE: [both | bootstrap-only | production-only]
INPUT SCHEMA: [Pydantic class — fields + validators]
OUTPUT SCHEMA: [Pydantic class — fields]
SERVICE FUNCTION: [which app/services/*.py file owns the logic]
RATE LIMIT: [e.g. 60/min/user for AI queries; 10/min/IP for /test endpoints]
```

## 2. File order (do not skip steps)

### Step A — Pydantic schema in `app/schemas/<resource>.py`

```python
# app/schemas/<resource>.py
from pydantic import BaseModel, Field

class FooCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    payload: dict | None = None

class FooResponse(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime
```

**Use `Field(...)` for validation**, not docstrings. Constraints visible in /docs.

### Step B — Service function in `app/services/<resource>_service.py`

Business logic lives HERE, not in the route. Service functions take `db: AsyncSession`, never `Depends(...)`.

```python
# app/services/foo_service.py
async def create_foo(db: AsyncSession, *, workspace_id: UUID, payload: FooCreate) -> Foo:
    foo = Foo(workspace_id=workspace_id, name=payload.name, ...)
    db.add(foo)
    await db.commit()
    await db.refresh(foo)
    return foo
```

### Step C — Route in `app/api/<resource>.py`

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.models.user import User, Workspace
from app.schemas.foo import FooCreate, FooResponse
from app.services import foo_service

router = APIRouter(prefix="/foos", tags=["foos"])

@router.post("", response_model=FooResponse, status_code=201)
async def create_foo(
    payload: FooCreate,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> FooResponse:
    foo = await foo_service.create_foo(db, workspace_id=workspace.id, payload=payload)
    return FooResponse.model_validate(foo)
```

**Rules:**
- Route handlers are **thin** — they validate, delegate, serialize. No SQL, no business logic.
- Use `response_model` for documented + validated responses.
- 201 for create, 204 for delete-no-body, 404 for not-found-in-workspace (not 403 — don't leak existence).

### Step D — Include router in `app/api/router.py`

```python
from app.api import foos
api_router.include_router(foos.router)
```

Profile-gated? Wrap with `if settings.FEATURE_FLAG: ...` like `internal_cron`.

### Step E — Rate limit (if user-facing or expensive)

In the route file:

```python
from app.middleware.rate_limit import limiter

@router.post("")
@limiter.limit("60/minute")
async def create_foo(request: Request, ...):  # first param MUST be `request: Request` for slowapi
    ...
```

Standard limits:
- Auth: `10/minute` per IP
- AI queries: `60/minute` per user
- SQL queries: `120/minute` per user
- Connection test endpoints (`/test`): `10/minute` per user
- MCP tool calls: `60/minute` per API key

### Step F — Frontend API client method in `apps/frontend/lib/api.ts`

```typescript
export const api = {
  // ...
  foos: {
    create: (body: { name: string }) =>
      request<FooResponse>('/foos', { method: 'POST', body: JSON.stringify(body) }),
    list: () => request<FooResponse[]>('/foos'),
    delete: (id: string) => request<void>(`/foos/${id}`, { method: 'DELETE' }),
  },
}
```

Don't `fetch()` from components — always go through `api.*`.

### Step G — Test in `apps/backend/tests/test_api/test_<resource>.py`

```python
async def test_create_foo_success(async_client, test_user):
    res = await async_client.post("/api/foos", json={"name": "test"},
                                   headers={"Authorization": f"Bearer {test_user.token}"})
    assert res.status_code == 201
    assert res.json()["name"] == "test"

async def test_create_foo_no_auth_returns_401(async_client):
    res = await async_client.post("/api/foos", json={"name": "test"})
    assert res.status_code == 401

async def test_other_workspace_foo_returns_404(async_client, test_user, other_user_foo):
    res = await async_client.get(f"/api/foos/{other_user_foo.id}",
                                  headers={"Authorization": f"Bearer {test_user.token}"})
    assert res.status_code == 404
```

## 3. Common gotchas

- **`@router.get("")` vs `@router.get("/")`** — both work but trailing slash redirects break CORS. Use no-trailing-slash.
- **slowapi requires `request: Request` as the FIRST parameter** of decorated routes. Without it you get cryptic errors.
- **Workspace check goes in the route, NOT the service.** Service trusts it received a workspace-scoped query.
- **`response_model` filters extra fields** — useful for hiding `password_hash` etc., but easy to lose data if your Pydantic class is too narrow.
- **Don't use `await db.flush()` then commit later** — just `commit()`. Async session is simple.

## 4. CHECK before declaring done

```
□ Schema added (or reused) in app/schemas/
□ Service function in app/services/<resource>_service.py with db: AsyncSession param
□ Route in app/api/<resource>.py uses Depends(get_current_user) + get_current_workspace
□ Router included in app/api/router.py
□ Frontend api.ts has a method for it (if user-callable)
□ Rate limit applied if user-callable
□ Test for happy path + missing-auth + cross-workspace
□ Curl test against http://localhost:8000/api/<path> returns expected status
```
