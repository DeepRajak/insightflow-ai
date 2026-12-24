---
name: add-connector
description: Use when adding a new data-source connector to InsightFlow AI (BigQuery, Snowflake, S3, Google Sheets, or any source beyond PostgreSQL, MySQL and a web address that returns JSON or CSV). Covers the test_connection, list_tables and load_table contract, errors that are safe to show, address checks, memory limits, encryption, schedules and the form on the Datasets page.
---

# Add a data source

There are three: `postgres.py`, `mysql.py` and `rest_api.py` in `apps/backend/app/services/connectors/`. Read `mysql.py` first.
It is the best model for a source with a blocking driver, because it shows every rule below in one file.

## 1. The contract

```python
async def test_connection(cfg: dict[str, Any]) -> tuple[bool, str]:
    """(worked, sentence for the reader). Never raises."""

async def list_tables(cfg: dict[str, Any]) -> list[str]:
    """What can be loaded. May raise SourceError."""

async def load_table(cfg: dict[str, Any], table: str, limit: int = 100_000) -> tuple[pl.DataFrame, str | None]:
    """Up to `limit` rows, newest first, and the column they were ordered by (None without a date)."""
```

A source without tables has `test_endpoint(cfg)` and `load_payload(cfg) -> DataFrame` instead, like `rest_api.py`.
`cfg` is already decrypted.

## 2. Decide first

```
SOURCE:      [bigquery]
DRIVER:      [package and version; does it block? how large is it in memory?]
SIGN-IN:     [user and password | key file | token]
FIELDS:      [every field the form asks for]
ROOM:        [the free server has 512 MB for everything, and a large SDK can cost 100 MB. Measure the import]
```

## 3. Rules every connector keeps

- **Import the driver inside a function.** A missing package must break this source, not the start of the app. Raise
  `SourceError("... sources are not available on this server.")`.
- **Blocking drivers run through `connectors/guard.py`**, in threads of their own, one source at a time, over a line that is cut
  when the time is up. One process serves everyone.
- **Errors become sentences.** Map the driver's codes to those in `connectors/errors.py` and raise `SourceError(...) from None`.
  The driver's own text can hold a user name or an address, so it is neither shown nor logged. Log its type and code.
- **Check the address, then connect to the address you checked.** Use `public_addresses(host, port)` from `utils/net.py`,
  or `public_client()` for HTTP. They raise `BlockedHost` for private and local addresses.
- **Read only.** Open a read-only session where the source has one.
- **Give up in time.** 10 seconds to connect and 60 seconds for a statement.
- **Bound the memory before reading.** `limit = min(limit, file_limits.max_rows(number_of_columns))`. Read the column list
  first, pick the date with `newest_column(columns)`, and ask for the newest rows in one query. Read them in batches with
  `fetch(cursor, names, limit)` from `frames.py`. Stream HTTP answers and stop at the limit.
- **Close the connection in `finally`.**

## 4. Files, in order

1. **`requirements.txt`**: the pinned driver. Production installs this file, tests add `requirements-dev.txt`.
2. **`connectors/<name>.py`**: as above.
3. **`services/etl_service.py`, `load_universal`**: a branch that returns `(frame, ordered_by)`. The settings are decrypted
   there already. If the table can be cut off at the row limit, add the source to `cut_off` in `load_clean`, so the page
   says that totals cover only those rows.
4. **`services/insights_service.py`, `CONNECTED`**: add the source type. Without it the source has no schedule, and a failure
   does not reach the Brief.
5. **`schemas/dataset.py`**: extend the `Literal` in `DatabaseConnectionRequest` if the fields are the same. Otherwise write
   a new request with limits on every field.
6. **`api/datasets.py`**: a `/test` route and a create route, both `@limiter.limit("10/minute")`, both with
   `get_current_workspace`, which refuses viewers. Copy `test_database` and `connect_database`. The parts that matter:

   ```python
   dataset = Dataset(
       workspace_id=workspace.id, user_id=user.id, name=payload.name, source_type="bigquery",
       connection={"_encrypted": encrypt(json.dumps(payload.model_dump())), "table": payload.table},
       eda_status="pending", refresh_cadence="daily",
   )
   db.add(dataset)
   audit.record(db, workspace.id, user, "dataset.added", dataset.name, source="bigquery", table=payload.table)
   await db.commit()
   await db.refresh(dataset)
   _queue_first_load(bg, dataset)
   ```

   In the test route, catch `etl_service.SAFE_TO_SHOW`. Those errors are written to be shown.
7. **Frontend**: the types and calls in `lib/api.ts`, a dialog in `components/upload/` built from `connect-form.tsx` (see
   `database-connect-modal.tsx`), a button in `connector-selector.tsx`, and its name and icon in
   `components/datasets/facts.ts`.

Billing is off, so no source is limited to a plan.

## 5. Check

```
[ ] The app starts without the driver installed
[ ] Tests as in tests/test_services/test_intake.py, with a fake driver: wrong password, no such table, slow source,
    private address refused, connection made to the checked address, no secret in any message or log line
[ ] A table with 200,000 rows loads the newest 100,000, and the page says so
[ ] A failed source shows its reason on the dataset page and under "Needs your attention" in the Brief
[ ] The schedule reads it again, and answers keep coming from the saved copy when the source is down
```
