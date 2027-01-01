"""Datasets: upload or connect one, load it again, and what is kept about it."""

import asyncio
import contextlib
import io
import json
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.api.common import after_answer
from app.config import settings
from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.middleware.rate_limit import limiter
from app.models.dataset import Dataset, Metric
from app.models.user import User, Workspace
from app.schemas.dataset import (
    ApiConnectionRequest,
    ConnectionTestResponse,
    DatabaseConnectionRequest,
    DatasetDetailResponse,
    DatasetListItem,
    DatasetUploadResponse,
)
from app.services import (
    audit,
    data_guard,
    dataset_uses,
    etl_service,
    insights_service,
    privacy,
    query_service,
    sample_data,
    share_service,
    storage_service,
)
from app.services.ai import service as ai_service
from app.services.connectors import guard
from app.services.connectors import mysql as mysql_conn
from app.services.connectors import postgres as pg_conn
from app.services.connectors import rest_api as api_conn
from app.utils.encryption import encrypt
from app.utils.heavy import heavy_work
from app.workers import eda_worker
from app.workers.eda_worker import run_eda_pipeline_impl

logger = logging.getLogger(__name__)

router = APIRouter()

PREVIEW_TIMEOUT_S = 20
MOST_DATASETS = 20  # in one workspace. Storage is limited too: with MAX_UPLOAD_MB at 10 these are at most 200 MB of files
_STILL_LOADING = "This dataset is still being analysed. Try again in a minute."


async def _find(db: AsyncSession, dataset_id: uuid.UUID, workspace: Workspace) -> Dataset:
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found")
    return ds


async def _room_for_one(db: AsyncSession, workspace: Workspace) -> None:
    there = await db.scalar(select(func.count(Dataset.id)).where(Dataset.workspace_id == workspace.id))
    if there and there >= MOST_DATASETS:
        raise HTTPException(409, (
            f"This workspace has {there} datasets, and {MOST_DATASETS} is the most it can hold. "
            "Delete one you no longer need, then add this one."
        ))


async def _add(
    db: AsyncSession, bg: BackgroundTasks, user: User, workspace: Workspace, dataset: Dataset, **detail: str
) -> Dataset:
    """Save a new dataset and queue its first load. Its file goes when it cannot be saved."""
    try:
        # Locked, so that two at once cannot both take the last place.
        await db.execute(select(Workspace.id).where(Workspace.id == workspace.id).with_for_update())
        await _room_for_one(db, workspace)
        db.add(dataset)
        audit.record(db, workspace.id, user, "dataset.added", dataset.name, thing=dataset, **detail)
        await db.commit()
    except BaseException:
        await _discard_unowned(db, dataset.file_path)
        raise
    await db.refresh(dataset)
    eda_worker.claim(str(dataset.id))
    after_answer(bg, db, run_eda_pipeline_impl, str(dataset.id))
    return dataset


async def _discard_unowned(db: AsyncSession, key: str | None) -> None:
    """Delete a file that no dataset came to own, or it would stay for ever.

    After a commit that failed on the way, only the database knows whether it was saved. When it cannot
    be asked the file stays: a row without its file is worse than a file without its row.
    """
    if not key:
        return
    try:
        await db.rollback()
        owned = await db.scalar(select(Dataset.id).where(Dataset.file_path == key).limit(1))
    except Exception as exc:
        logger.warning("Maybe left behind in storage: %s (%s)", key, type(exc).__name__)
        return
    if not owned:
        await query_service.discard(key)


@contextlib.asynccontextmanager
async def _loading_again(bg: BackgroundTasks, db: AsyncSession, ds: Dataset) -> AsyncIterator[None]:
    """Queue another load once the block has saved its change. 409 while one is queued or running."""
    # Taken before the first await, so two requests at once cannot both get through.
    dataset_id = str(ds.id)
    if not eda_worker.claim(dataset_id):
        raise HTTPException(409, _STILL_LOADING)
    try:
        yield
    except BaseException as exc:
        eda_worker.release(dataset_id)
        if isinstance(exc, StaleDataError):  # someone deleted it meanwhile
            await db.rollback()
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found") from exc
        raise
    after_answer(bg, db, run_eda_pipeline_impl, dataset_id)


def _mark_pending(ds: Dataset) -> None:
    """Also closes the dataset to questions until the load is done."""
    if ds.eda_status == "failed":
        ds.ai_summary = None  # it holds the reason, which would read as the summary during the new attempt
    ds.eda_status = "pending"


@router.post("/upload", response_model=DatasetUploadResponse, status_code=201)
@limiter.limit("10/minute")
async def upload_dataset(
    request: Request,
    bg: BackgroundTasks,
    file: UploadFile,
    name: str | None = None,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetUploadResponse:
    await _room_for_one(db, workspace)
    await db.commit()  # lets go of the connection while the file is on its way to storage
    body, suffix = await _read_upload(file)
    s3_key = await storage_service.upload_bytes(body, file.filename or "", workspace.id)

    dataset = await _add(db, bg, user, workspace, Dataset(
        workspace_id=workspace.id,
        user_id=user.id,
        name=(name or file.filename or "Untitled")[:255],
        source_type=suffix.lstrip("."),
        file_path=s3_key,
        eda_status="pending",
    ), source=suffix.lstrip("."))
    return DatasetUploadResponse(
        dataset_id=dataset.id,
        status="processing",
        message="File uploaded; analysis in progress.",
    )


async def _read_upload(file: UploadFile) -> tuple[bytes, str]:
    if not file.filename:
        raise HTTPException(400, "The file came without a name. Choose it again.")
    suffix = "." + file.filename.rsplit(".", 1)[-1].lower()
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024
    body = await file.read(limit + 1)
    if len(body) > limit:
        raise HTTPException(413, (
            f"This file is larger than {settings.MAX_UPLOAD_MB} MB, the most this server can work with. "
            "Remove columns or older rows you do not need, then upload it again."
        ))
    if problem := await asyncio.to_thread(etl_service.refusal, body, suffix):
        raise HTTPException(400, problem)
    return body, suffix


@router.post("/sample", response_model=DatasetUploadResponse, status_code=201)
@limiter.limit("5/minute")
async def add_sample_dataset(
    request: Request,
    bg: BackgroundTasks,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetUploadResponse:
    """Load the made-up shop, so there is something to explore before connecting real data."""
    def build() -> bytes:
        buffer = io.BytesIO()
        sample_data.build(datetime.now(UTC).date()).write_parquet(buffer)
        return buffer.getvalue()

    await _room_for_one(db, workspace)
    await db.commit()
    key = await storage_service.upload_bytes(await asyncio.to_thread(build), sample_data.FILE_NAME, workspace.id)
    dataset = await _add(db, bg, user, workspace, Dataset(
        workspace_id=workspace.id, user_id=user.id, name=sample_data.NAME,
        source_type="parquet", file_path=key, eda_status="pending",
    ), source="sample")
    return DatasetUploadResponse(
        dataset_id=dataset.id, status="processing", message="Sample data added; analysis in progress."
    )


@router.get("", response_model=list[DatasetListItem])
async def list_datasets(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[DatasetListItem]:
    # Only what the list shows. The profile of one dataset can be hundreds of kilobytes.
    rows = (await db.execute(
        select(
            Dataset.id, Dataset.name, Dataset.source_type, Dataset.eda_status, Dataset.row_count, Dataset.col_count,
            Dataset.file_path, Dataset.source_error, Dataset.last_refreshed, Dataset.created_at, Dataset.updated_at,
        ).where(Dataset.workspace_id == workspace.id).order_by(Dataset.created_at.desc())
    )).all()
    last = await data_guard.at_last_load(db, [r.id for r in rows]) if rows else {}
    return [
        DatasetListItem(
            **{k: v for k, v in r._mapping.items() if k != "file_path"},
            is_sample=sample_data.is_sample(r.file_path), **last.get(r.id, {}),
        )
        for r in rows
    ]


@router.get("/{dataset_id}", response_model=DatasetDetailResponse)
async def get_dataset(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetDetailResponse:
    ds = await _find(db, dataset_id, workspace)
    metrics_res = await db.execute(select(Metric).where(Metric.dataset_id == ds.id))
    metrics = [
        {
            "id": str(m.id),
            "kind": m.kind,
            "name": m.name,
            "expression": m.expression,
            "data_type": m.data_type,
            "format": m.format,
            "description": m.description,
        }
        for m in metrics_res.scalars()
    ]
    return DatasetDetailResponse(
        id=ds.id,
        name=ds.name,
        source_type=ds.source_type,
        eda_status=ds.eda_status,
        row_count=ds.row_count,
        col_count=ds.col_count,
        schema_info=ds.schema_info,
        eda_report=ds.eda_report,
        ai_summary=ds.ai_summary,
        kpis=ds.kpis,
        cleaning_report=ds.cleaning_report,
        metrics=metrics,
        context_notes=ds.context_notes,
        refresh_cadence=ds.refresh_cadence,
        last_refreshed=ds.last_refreshed,
        pulse=ds.pulse,
        source_error=ds.source_error,
        created_at=ds.created_at,
        updated_at=ds.updated_at,
        is_sample=sample_data.is_sample(ds.file_path),
        **(await data_guard.at_last_load(db, [ds.id])).get(ds.id, {}),
    )


class Rename(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=255)


@router.patch("/{dataset_id}")
async def rename_dataset(
    dataset_id: uuid.UUID,
    payload: Rename,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ds = await _find(db, dataset_id, workspace)
    if payload.name != ds.name:
        audit.record(db, workspace.id, user, "dataset.renamed", payload.name, was=ds.name, thing=ds)
        ds.name = payload.name
        await db.commit()
    return {"id": str(ds.id), "name": ds.name}


@router.delete("/{dataset_id}")
async def delete_dataset(
    dataset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ds = await _find(db, dataset_id, workspace)
    # Locked and read again, so that a load which ends just now cannot leave its copy behind.
    files = (await db.execute(
        select(Dataset.file_path, Dataset.clean_path).where(Dataset.id == ds.id).with_for_update()
    )).one_or_none()
    if not files:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found")
    audit.record(db, workspace.id, user, "dataset.deleted", ds.name, thing=ds)
    await db.delete(ds)
    await db.commit()
    # After the commit: a row without its file is worse than a file without its row.
    query_service.evict_dataset(str(dataset_id))
    await query_service.discard(*files)
    return {"status": "deleted"}


@router.post("/database/test", response_model=ConnectionTestResponse)
@limiter.limit("10/minute")
async def test_database(
    request: Request,
    payload: DatabaseConnectionRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> ConnectionTestResponse:
    cfg = payload.model_dump()
    connector = pg_conn if payload.source_type == "postgres" else mysql_conn
    try:
        async with guard.testing():
            ok, msg = await connector.test_connection(cfg)
            tables = await connector.list_tables(cfg) if ok else None
    except etl_service.SAFE_TO_SHOW as exc:  # no turn came, or it would not list its tables
        return ConnectionTestResponse(ok=False, message=str(exc))
    return ConnectionTestResponse(ok=ok, message=msg, tables=tables)


@router.post("/database", response_model=DatasetUploadResponse, status_code=201)
@limiter.limit("10/minute")
async def connect_database(
    request: Request,
    bg: BackgroundTasks,
    payload: DatabaseConnectionRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetUploadResponse:
    cfg_dict = payload.model_dump()
    encrypted = encrypt(json.dumps(cfg_dict))
    dataset = await _add(db, bg, user, workspace, Dataset(
        workspace_id=workspace.id,
        user_id=user.id,
        name=payload.name,
        source_type=payload.source_type,
        connection={"_encrypted": encrypted, "table": payload.table},
        eda_status="pending",
        refresh_cadence="daily",
    ), source=payload.source_type, table=payload.table)
    return DatasetUploadResponse(dataset_id=dataset.id, status="processing")


@router.post("/api/test", response_model=ConnectionTestResponse)
@limiter.limit("10/minute")
async def test_api(
    request: Request,
    payload: ApiConnectionRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> ConnectionTestResponse:
    cfg = payload.model_dump()
    try:
        async with guard.testing():
            ok, msg = await api_conn.test_endpoint(cfg)
    except etl_service.SAFE_TO_SHOW as exc:
        return ConnectionTestResponse(ok=False, message=str(exc))
    return ConnectionTestResponse(ok=ok, message=msg)


@router.post("/api", response_model=DatasetUploadResponse, status_code=201)
@limiter.limit("10/minute")
async def connect_api(
    request: Request,
    bg: BackgroundTasks,
    payload: ApiConnectionRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetUploadResponse:
    encrypted = encrypt(json.dumps(payload.model_dump()))
    dataset = await _add(db, bg, user, workspace, Dataset(
        workspace_id=workspace.id,
        user_id=user.id,
        name=payload.name,
        source_type="api",
        connection={"_encrypted": encrypted},
        eda_status="pending",
        refresh_cadence="daily",
    ), source="api")
    return DatasetUploadResponse(dataset_id=dataset.id, status="processing")


@router.get("/{dataset_id}/preview")
async def preview_dataset(
    dataset_id: uuid.UUID,
    limit: int = 100,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ds = await _find(db, dataset_id, workspace)

    # Never a second load beside the one that is running.
    if ds.eda_status in ("pending", "running"):
        raise HTTPException(409, _STILL_LOADING)
    if ds.eda_status != "done":
        raise HTTPException(409, "This dataset could not be read, so there are no rows to show. Load it again first.")
    cap = min(max(limit, 1), 1000)
    try:
        rows = await asyncio.wait_for(query_service.preview(ds, cap), timeout=PREVIEW_TIMEOUT_S)
    except TimeoutError as exc:
        # The load goes on without this request, so the next one is likely to find it done.
        raise HTTPException(504, "The rows are still loading. Try again in a few seconds.") from exc
    except query_service.QueryError as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:
        logger.exception("Preview failed for %s", ds.id)
        raise HTTPException(503, "The rows of this dataset could not be loaded. Try again in a minute.") from exc
    return {"rows": rows, "row_count_total": ds.row_count}


class ContextNotes(BaseModel):
    notes: str = Field(max_length=4000)


@router.put("/{dataset_id}/notes")
async def set_context_notes(
    dataset_id: uuid.UUID,
    payload: ContextNotes,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Save business rules the AI must follow, e.g. "revenue excludes refunded orders"."""
    ds = await _find(db, dataset_id, workspace)
    audit.record(db, workspace.id, user, "dataset.rules_changed", ds.name, thing=ds)
    ds.context_notes = payload.notes.strip() or None
    await db.commit()
    return {"status": "saved", "notes": ds.context_notes}


@router.put("/{dataset_id}/cadence")
async def set_cadence(
    dataset_id: uuid.UUID,
    payload: dict,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """How often a connected source is loaded again and scanned for changes."""
    cadence = payload.get("cadence")
    if cadence not in {"manual", "hourly", "daily", "weekly"}:
        raise HTTPException(400, "cadence must be one of: manual, hourly, daily, weekly")
    ds = await _find(db, dataset_id, workspace)
    if cadence != "manual" and ds.source_type not in insights_service.CONNECTED:
        raise HTTPException(409, "This is a file, so it changes when you upload a newer one. There is nothing to check on a schedule.")
    audit.record(db, workspace.id, user, "dataset.schedule_changed", ds.name, was=ds.refresh_cadence, now=cadence, thing=ds)
    ds.refresh_cadence = cadence
    await db.commit()
    return {"status": "updated", "cadence": cadence}


@router.post("/{dataset_id}/reprocess", status_code=202)
@limiter.limit("6/minute")
async def reprocess_dataset(
    request: Request,
    bg: BackgroundTasks,
    dataset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Load a dataset again: after a failure or a restart, or to get the latest rows of a source."""
    ds = await _find(db, dataset_id, workspace)
    async with _loading_again(bg, db, ds):
        query_service.evict_dataset(str(dataset_id))  # makes room for the rows that are coming
        audit.record(db, workspace.id, user, "dataset.reloaded", ds.name, thing=ds)
        _mark_pending(ds)
        await db.commit()
    return {"status": "queued", "dataset_id": str(dataset_id)}


@router.post("/{dataset_id}/replace", status_code=202)
@limiter.limit("10/minute")
async def replace_file(
    request: Request,
    bg: BackgroundTasks,
    dataset_id: uuid.UUID,
    file: UploadFile,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Swap in a newer file. Definitions, goals and verified answers stay, and the change is checked."""
    ds = await _find(db, dataset_id, workspace)
    if not ds.file_path:
        raise HTTPException(409, "This dataset is a live connection. Reload it instead.")
    async with _loading_again(bg, db, ds):
        await db.commit()  # lets go of the connection: reading the new file can wait behind a load
        body, suffix = await _read_upload(file)
        new_key = await storage_service.upload_bytes(body, file.filename or "", workspace.id)
        try:
            await _check_replacement(new_key)
            old_key, ds.file_path, ds.source_type = ds.file_path, new_key, suffix.lstrip(".")
            _mark_pending(ds)
            audit.record(db, workspace.id, user, "dataset.replaced", ds.name, file=file.filename, thing=ds)
            await db.commit()
        except BaseException:
            await _discard_unowned(db, new_key)
            raise
        query_service.evict_dataset(str(dataset_id))
        await query_service.discard(old_key)
    return {"status": "queued", "dataset_id": str(dataset_id)}


async def _check_replacement(key: str) -> None:
    """Read the new file before letting go of the old one, so a bad file changes nothing."""
    code = 400
    try:
        async with heavy_work():
            empty = (await etl_service.load_dataset_dataframe(key)).is_empty()
        problem = "This file has no rows." if empty else None
    except etl_service.SAFE_TO_SHOW as exc:
        problem, code = str(exc), 413 if isinstance(exc, etl_service.TooLarge) else 400
    except Exception:
        logger.exception("Replacement %s could not be read", key)
        problem = "This file could not be read."
    if problem:
        raise HTTPException(code, f"{problem} The current data is unchanged.")


@router.get("/{dataset_id}/uses")
async def get_uses(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, list[dict[str, str]]]:
    """The investigations, goals and dashboards that were built on it."""
    return await dataset_uses.uses(db, await _find(db, dataset_id, workspace))


@router.get("/{dataset_id}/changes")
async def get_changes(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """What was different at each load, newest first."""
    ds = await _find(db, dataset_id, workspace)
    return [
        {
            "loaded_at": s.loaded_at.isoformat(), "rows": s.row_count,
            "compared": bool(s.compared), "changes": s.changes or [],
        }
        for s in await data_guard.history(db, ds.id)
    ]


class PrivacyChange(BaseModel):
    hidden: dict[str, bool] = Field(min_length=1, max_length=500)


@router.get("/{dataset_id}/ai-context")
async def get_ai_context(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Exactly what a model is told about this dataset, and which columns are kept from it."""
    ds = await _find(db, dataset_id, workspace)
    marks = ds.sensitive_columns or {}
    return {
        "context": await ai_service.dataset_context(db, ds) if ds.schema_info else "",
        "columns": [
            {
                "name": c["name"], "type": c["type"], "hidden": bool(marks.get(c["name"], {}).get("hidden")),
                "reason": privacy.KINDS.get(marks.get(c["name"], {}).get("kind", "")),
                "source": marks.get(c["name"], {}).get("source"),
            }
            for c in (ds.schema_info or {}).get("columns", [])
        ],
    }


@router.put("/{dataset_id}/privacy", status_code=202)
@limiter.limit("10/minute")
async def set_privacy(
    request: Request,
    bg: BackgroundTasks,
    dataset_id: uuid.UUID,
    payload: PrivacyChange,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Hide columns from the AI, or show them. Summaries and figures are then worked out again."""
    ds = await _find(db, dataset_id, workspace)
    known = {c["name"] for c in (ds.schema_info or {}).get("columns", [])}
    missing = [name for name in payload.hidden if name not in known]
    if missing:
        raise HTTPException(400, f"There is no column called {missing[0]}.")
    async with _loading_again(bg, db, ds):
        marks, now = dict(ds.sensitive_columns or {}), datetime.now(UTC).isoformat()
        for name, hide in payload.hidden.items():
            marks[name] = {
                "kind": marks.get(name, {}).get("kind", "other"), "source": "person", "hidden": hide,
                "changed_at": now,  # until a load after this has finished, a failed one opens nothing. See recovery.py
            }
        ds.sensitive_columns = marks
        ds.ai_summary = None  # it may quote what is hidden now
        # What is already public has to go too, or hiding a column would only seem to work.
        links_closed = await share_service.close_links_showing(db, ds, {n for n, hide in payload.hidden.items() if hide})
        audit.record(
            db, workspace.id, user, "dataset.privacy_changed", ds.name,
            hidden=", ".join(n for n, h in payload.hidden.items() if h),
            shown=", ".join(n for n, h in payload.hidden.items() if not h),
            links_closed=links_closed or None, thing=ds,
        )
        _mark_pending(ds)  # no questions until nothing stored mentions the hidden values
        await db.commit()
    return {"status": "queued", "hidden": privacy.hidden_columns(ds), "links_closed": links_closed}
