---
name: debug-eda-failure
description: Use when a dataset does not finish loading or finishes incomplete, for example eda_status stays 'pending' or 'running', eda_status is 'failed', the dataset page says it could not be read, a connected source has a source_error, or the summary, key figures or definitions are missing. Covers the order of the pipeline, where the reason is stored, what a restart does, and the known failure modes.
---

# Debug a dataset that will not load

A first load, "Read again", a newer file and a changed privacy setting all go through `run_eda_pipeline_impl` in
`app/workers/eda_worker.py`. A schedule uses the same pipeline through `insights_service.py`, without the AI steps.
It runs inside the web process. There is no separate worker.

## 1. What runs, in order

```
claim(dataset_id)                       one load per dataset at a time
eda_status = 'running'
pipeline.refresh_dataset(introduce=True)
  etl_service.fetch                     download or query, one connected source at a time
  heavy_work()                          one heavy job at a time in the whole app, so a load can wait here
    etl_service.load_clean              check the size, clean. Polars only, no pandas
    privacy.refresh                     which columns are private, before any model is asked
    query_service.save_copy             the cleaned rows as Parquet: ds.clean_path. Every answer reads this copy
    etl_service.infer_schema
    eda_service.compute_eda
    query_service.prime                 loads DuckDB
  share_service.close_links_showing     links that show a column which is now private
  metrics_service.autogenerate_metrics  AI. Without an answer, definitions come from the column names
  profile, key figures, pulse, data_guard, goals
  ai_service.generate_eda_summary       AI. Without an answer, a plain summary
insights_service.scan_dataset           a failure here is logged and the load still finishes
eda_status = 'done'                     last, so the page never says "ready" too early
```

**An AI failure does not fail a load.** If `eda_status` is `failed`, look at reading, cleaning or memory.

Status is one of `pending`, `running`, `done`, `failed`.

## 2. Find the reason

1. **On the page, or in the row.** When a load fails, the sentence people see is in `datasets.ai_summary`. For a connected
   source it is also in `datasets.source_error`. A failed scheduled reload sets `source_error` and keeps the old data.

   ```sql
   SELECT id, name, source_type, eda_status, ai_summary, source_error, last_refreshed, clean_path IS NOT NULL AS has_copy
   FROM datasets ORDER BY created_at DESC LIMIT 10;
   ```

   Ask before you run this against a real database. The `.env` files in this project point at production.
2. **In the log**, for the traceback: `Analysis failed for dataset <id>` and `Could not load <id>`. Driver text is left out
   on purpose, because it can hold passwords. You get its type and code.

| Sentence or log line | Meaning | Do |
|---|---|---|
| "The server restarted while this was running. Try again." | `recovery.close_interrupted` found it unfinished at start-up | Press "Try again". If it happens every time, the load itself ends the server: check memory |
| "Something went wrong while working through this data. Try again." | An error nobody planned for | Read the traceback. Fix it, or give it a sentence of its own |
| "This file could not be read. Check that it opens on your computer..." | The reader or the cleaner failed | Reproduce with the file, see below |
| A sentence about size, columns or cells | `TooLarge` from `file_limits.py` or `etl_service.py` | Working as meant. Limits: `MAX_UPLOAD_MB` 10, `MAX_CELLS` 5,000,000, 1,000 columns |
| "The database could not be reached..." and similar | `SourceError` from `connectors/errors.py` | Test the connection. The source or its sign-in changed |
| A sentence about a private or local address | `BlockedHost` from `utils/net.py` | Working as meant |
| `Another load of <id> took over` | `Superseded`: privacy or the file changed during the load | Nothing. The newer load finishes the job |
| `cryptography.fernet.InvalidToken` | `ENCRYPTION_KEY` changed since the source was connected | Restore the key, or connect the source again |
| `UndefinedColumn` or `UndefinedTable` | The database is behind the code | Run the migrations against the address without `-pooler` |
| `NoSuchKey` from storage | The original file is not where `file_path` says | Compare the bucket and `AWS_ENDPOINT_URL_S3` |

## 3. It says "pending" or "running" and nothing happens

- **Another load is running.** `heavy_work()` lets one through at a time. On the free server a 9 MB file can take a while.
- **The server restarted.** At start-up the row becomes `failed` with the sentence above. A row that is still `running` after
  a restart means start-up did not get that far: read the start of the log.
- **The load hangs.** `claim` refuses a second load for 15 minutes, then lets one through.
- **The page stopped asking.** It asks less and less often and stops after 10 minutes. Reload it.
- **A new code path set `pending` without queueing a load.** Copy `_queue_first_load` in `api/datasets.py`: claim, then
  `bg.add_task`. And never put `heavy_work()` inside `heavy_work()`. The inner one waits for ever.

## 4. Run it again

"Try again" and "Read the file again" call `POST /api/sources/{id}/reprocess`, at most 6 times a minute. Do not change
`eda_status` by hand.

## 5. Reproduce it

Without any cloud service, from `apps/backend`:

```powershell
.venv/Scripts/python.exe scripts/run_local.py     # API on :8000, SQLite and a local folder
```

Upload the file there, or write a test with the `load` fixture. It runs the real pipeline on a frame and raises what the
pipeline raises, so check the result and not the status:

```python
async def test_the_broken_case(load):
    ds = await load(pl.DataFrame({"day": ["2026-01-01", "2026-01-02"], "amount": ["1,200", "900"]}))
    assert ds.row_count == 2
```

For a file that will not read, `tests/test_services/test_intake.py` has examples of each kind.

## 6. It is "done" but something is missing

| Missing | Usual reason |
|---|---|
| A good summary | No model answered, or the calls for the day were used up. The plain one was written. "Read again" retries |
| Definitions with sensible names | The same. They come from column names then, and can be edited on the page |
| Findings, goals, investigations | No date column was recognised. See "Worth knowing" on the page, then `cleaning_service.py` |
| Some rows of a connected table | Only the newest 100,000 are loaded. The page says so |

## Check

```
[ ] The reason was read in ai_summary, source_error or the traceback, not guessed
[ ] The failing file or frame is now a test
[ ] The person sees a sentence that says what to do
[ ] A new failure mode is in the table above
```
