---
name: add-connector
description: Use when adding a new data-source connector to InsightFlow AI — Snowflake, BigQuery, S3, Google Drive, or any other source beyond the existing PostgreSQL/MySQL/REST API connectors. Encodes the test_connection → list_tables → query_table interface, encryption pattern, plan gating, optional dependency handling (lazy import), and the EDA pipeline integration.
---

# Add a new data-source connector

InsightFlow already has connectors for Postgres, MySQL, and REST API. New connectors plug into the SAME contract so the EDA worker, AI service, and `/sources/database` endpoints work without changes.

## 1. The connector contract

Every connector module in `app/services/connectors/` exposes these three async functions:

```python
async def test_connection(cfg: dict) -> tuple[bool, str]:
    """(success, human-readable-message). 5-second timeout."""

async def list_tables(cfg: dict) -> list[str]:
    """Enumerate tables/datasets the user can query."""

async def query_table(cfg: dict, table_name: str, limit: int = 100_000) -> pl.DataFrame:
    """Pull rows into a Polars DataFrame. Add LIMIT before sending."""
```

`cfg` is the decrypted config dict (host/port/credentials/etc). The endpoint encrypts it BEFORE storage; the connector only sees plaintext at query time.

## 2. Plan first

```
SOURCE: [snowflake | bigquery | s3 | gdrive | mongodb | ...]
PLAN GATE: [business | pro | free] — per PLAN_LIMITS
DEPENDENCY: [snowflake-connector-python | google-cloud-bigquery | boto3 | google-api-python-client | ...]
LAZY IMPORT: [yes — the dep should NOT crash boot if missing]
AUTH FORMAT: [user/pass | service account JSON | API key | OAuth token]
CFG SCHEMA: [list every field — they will surface in the connection modal]
```

## 3. File order

### Step A — Add dependency to `requirements.txt`

```
# requirements.txt
snowflake-connector-python==3.13.0     # for the snowflake connector
google-cloud-bigquery==3.25.0          # for the bigquery connector
```

Pin the version. Rebuild the backend Docker image after adding deps.

### Step B — Write the connector with LAZY import

```python
# app/services/connectors/snowflake.py
"""Snowflake connector — requires snowflake-connector-python (lazy-imported).

Lazy import keeps boot-time happy when the optional dep is missing — we only
fail at query time, with a clear "install ..." message.
"""
from __future__ import annotations

import asyncio
import polars as pl

CONNECT_TIMEOUT = 5

def _import_sdk():
    try:
        import snowflake.connector as sf
        return sf
    except ImportError as exc:
        raise RuntimeError(
            "snowflake-connector-python not installed. "
            "Add it to requirements.txt and rebuild the backend image."
        ) from exc

def _open(cfg: dict):
    sf = _import_sdk()
    return sf.connect(
        account=cfg["account"], user=cfg["username"], password=cfg["password"],
        warehouse=cfg["warehouse"], database=cfg["database"], schema=cfg.get("schema", "PUBLIC"),
        login_timeout=CONNECT_TIMEOUT,
    )

async def test_connection(cfg: dict) -> tuple[bool, str]:
    try:
        conn = await asyncio.to_thread(_open, cfg)
        conn.close()
        return True, "Connection successful"
    except Exception as exc:
        return False, f"Connection failed: {exc}"

async def list_tables(cfg: dict) -> list[str]:
    def _go():
        conn = _open(cfg)
        try:
            cur = conn.cursor()
            cur.execute("SHOW TABLES")
            rows = cur.fetchall()
            return [r[1] for r in rows]
        finally:
            conn.close()
    return await asyncio.to_thread(_go)

async def query_table(cfg: dict, table_name: str, limit: int = 100_000) -> pl.DataFrame:
    def _go():
        conn = _open(cfg)
        try:
            cur = conn.cursor()
            cur.execute(f'SELECT * FROM "{table_name}" LIMIT {int(limit)}')
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
            return pl.DataFrame(rows, schema=cols, orient="row")
        finally:
            conn.close()
    return await asyncio.to_thread(_go)
```

**Why lazy import:** the existing MySQL connector (`mysql.py`) made `import mysql.connector` lazy after `email-validator` and `pyarrow` taught us missing optional deps crash app boot. Follow the same shape.

**Why `asyncio.to_thread`:** Snowflake's driver is sync. Don't block the event loop — push to thread pool.

### Step C — Wire into `etl_service.load_universal`

```python
# app/services/etl_service.py
async def load_universal(dataset: Dataset) -> pl.DataFrame:
    if dataset.source_type in {"csv", "xlsx", "xls", "parquet"}:
        return await _load_file(dataset)
    if dataset.source_type == "postgres":
        from app.services.connectors import postgres
        cfg = decrypt_cfg(dataset.connection)
        return await postgres.query_table(cfg, cfg["table"])
    if dataset.source_type == "snowflake":          # NEW
        from app.services.connectors import snowflake
        cfg = decrypt_cfg(dataset.connection)
        return await snowflake.query_table(cfg, cfg["table"])
    raise ValueError(f"Unsupported source_type: {dataset.source_type}")
```

### Step D — Add a request schema in `app/schemas/dataset.py`

```python
class SnowflakeConnectionRequest(BaseModel):
    name: str
    source_type: Literal["snowflake"] = "snowflake"
    account: str            # e.g. "ab12345.us-east-1"
    warehouse: str
    database: str
    schema: str = "PUBLIC"
    username: str
    password: str
    role: str | None = None
    table: str              # which table to ingest
```

### Step E — Add endpoint in `app/api/datasets.py`

```python
@router.post("/warehouse/test", response_model=ConnectionTestResponse)
async def test_warehouse(
    payload: SnowflakeConnectionRequest,
    user: User = Depends(get_current_user),
) -> ConnectionTestResponse:
    _check_business_plan(user)              # NEW helper — see step F
    cfg = payload.model_dump()
    ok, msg = await snowflake.test_connection(cfg)
    tables = await snowflake.list_tables(cfg) if ok else None
    return ConnectionTestResponse(ok=ok, message=msg, tables=tables)

@router.post("/warehouse", response_model=DatasetUploadResponse, status_code=201)
async def connect_warehouse(
    bg: BackgroundTasks, payload: SnowflakeConnectionRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetUploadResponse:
    _check_business_plan(user)
    cfg_dict = payload.model_dump()
    encrypted = encrypt(json.dumps(cfg_dict))
    dataset = Dataset(
        workspace_id=workspace.id, user_id=user.id,
        name=payload.name, source_type=payload.source_type,
        connection={"_encrypted": encrypted, "table": payload.table},
        eda_status="pending",
    )
    db.add(dataset); await db.commit(); await db.refresh(dataset)
    bg.add_task(run_eda_pipeline_impl, str(dataset.id))
    return DatasetUploadResponse(dataset_id=dataset.id, status="processing")
```

### Step F — Plan gating helper

```python
# Inline in datasets.py (or move to app/utils/plan.py if it grows)
def _check_business_plan(user: User) -> None:
    if not settings.BILLING_ENABLED:
        return  # Profile B: unmetered, no gating
    if user.plan != "business":
        raise HTTPException(403, "Warehouse connectors require the Business plan")
```

### Step G — Frontend: connection modal

`apps/frontend/components/upload/SnowflakeConnectionModal.tsx`:
- Form fields matching `SnowflakeConnectionRequest`
- "Test Connection" button → calls `api.datasets.testWarehouse(payload)` → on success shows list of tables in a dropdown
- "Connect" button → calls `api.datasets.connectWarehouse(payload)` → redirects to `/datasets/[id]`

Wire into `ConnectorSelector.tsx` as a new connector card.

### Step H — Frontend api.ts methods

```typescript
api.datasets = {
  // ...
  testWarehouse: (body: SnowflakeConfig) =>
    request<{ok: boolean; message: string; tables?: string[]}>('/sources/warehouse/test',
      { method: 'POST', body: JSON.stringify(body) }),
  connectWarehouse: (body: SnowflakeConfig) =>
    request<{dataset_id: string}>('/sources/warehouse',
      { method: 'POST', body: JSON.stringify(body) }),
}
```

## 4. Common gotchas

- **Decrypting config:** `decrypt_cfg(dataset.connection)` unwraps the `{"_encrypted": "..."}` envelope. There's no helper yet — you'll need to write `decrypt_cfg` once and reuse it.
- **BigQuery service account JSON** can be large — store as a single Fernet-encrypted blob, don't try to split.
- **S3 connector** is unusual: it doesn't query, it lists files and ingests them as files (re-uses the file loader). Treat its `query_table` as "download + load CSV/Parquet".
- **Always close connections** — use try/finally, not context managers, since the SDK might be sync.
- **`asyncio.to_thread` for ALL sync SDKs** — never `await sync_call()` directly; you'll block the event loop and tank latency for every other user.

## 5. CHECK

```
□ Dependency added to requirements.txt with pinned version
□ Backend Docker image rebuilt (or pip install in dev container)
□ Connector file lazy-imports the SDK; missing dep raises clear error at query time only
□ test_connection / list_tables / query_table all implemented + async-safe (asyncio.to_thread for sync SDKs)
□ etl_service.load_universal routes the new source_type
□ Request schema in app/schemas/dataset.py with all fields validated
□ Endpoint in api/datasets.py uses encrypt(json.dumps(cfg)) before storage
□ Plan gating via _check_business_plan (no-op in Profile B)
□ Frontend modal + ConnectorSelector card + api.ts methods
□ End-to-end test: create dataset → EDA runs → AI query against the table works
□ Credentials NEVER appear in logs (grep app logs for "password" → should be empty)
```
