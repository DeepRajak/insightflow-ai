"""Datasets API — Phase 2."""
from __future__ import annotations

import asyncio
import logging
import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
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
from app.middleware.rate_limit import limiter
from app.services import etl_service, query_service, storage_service
from app.services.connectors import mysql as mysql_conn
from app.services.connectors import postgres as pg_conn
from app.services.connectors import rest_api as api_conn
from app.utils.encryption import encrypt
from app.workers.eda_worker import run_eda_pipeline_impl

logger = logging.getLogger(__name__)

router = APIRouter()

ALLOWED_SUFFIXES = {".csv", ".xlsx", ".xls", ".parquet"}
MAX_BYTES_FREE = 10 * 1024 * 1024  # 10MB free tier; bootstrap is unmetered above this
PREVIEW_TIMEOUT_S = 20


@router.post("/upload", response_model=DatasetUploadResponse, status_code=201)
async def upload_dataset(
    bg: BackgroundTasks,
    file: UploadFile,
    name: str | None = None,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetUploadResponse:
    if not file.filename:
        raise HTTPException(400, "Missing filename")
    suffix = "." + file.filename.rsplit(".", 1)[-1].lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(400, f"Unsupported file type {suffix}")
    body = await file.read()
    if len(body) > MAX_BYTES_FREE * 10:  # bootstrap soft ceiling 100MB
        raise HTTPException(413, "File exceeds 100MB bootstrap ceiling")
    if not etl_service.validate_magic_bytes(body, suffix):
        raise HTTPException(400, "File contents do not match declared extension")

    s3_key = await storage_service.upload_bytes(body, file.filename, workspace.id)

    dataset = Dataset(
        workspace_id=workspace.id,
        user_id=user.id,
        name=name or file.filename,
        source_type=suffix.lstrip("."),
        file_path=s3_key,
        eda_status="pending",
    )
    db.add(dataset)
    await db.commit()
    await db.refresh(dataset)

    # In Profile B, runs in-process via FastAPI BackgroundTasks.
    # In Profile A, would dispatch via Celery (see directive §2.6).
    bg.add_task(run_eda_pipeline_impl, str(dataset.id))

    return DatasetUploadResponse(
        dataset_id=dataset.id,
        status="processing",
        message="File uploaded; analysis in progress.",
    )


@router.get("", response_model=list[DatasetListItem])
async def list_datasets(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[DatasetListItem]:
    res = await db.execute(
        select(Dataset).where(Dataset.workspace_id == workspace.id).order_by(Dataset.created_at.desc())
    )
    return [DatasetListItem.model_validate(d) for d in res.scalars()]


@router.get("/{dataset_id}", response_model=DatasetDetailResponse)
async def get_dataset(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetDetailResponse:
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found")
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
        created_at=ds.created_at,
    )


@router.delete("/{dataset_id}")
async def delete_dataset(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found")
    if ds.file_path:
        try:
            await storage_service.delete_object(ds.file_path)
        except Exception as exc:
            # Object-store delete failed — keep going so the user can still drop
            # the dataset row, but log loudly so we know to GC the orphan later.
            logger.warning(
                "Orphaned S3/R2 object: dataset=%s key=%s err=%s",
                ds.id, ds.file_path, exc,
            )
    # Evict any cached DuckDB connection so we don't leak the file handle and
    # so a UUID-reuse can't serve stale data.
    query_service.evict_dataset(str(dataset_id))
    await db.delete(ds)
    await db.commit()
    return {"status": "deleted"}


@router.post("/database/test", response_model=ConnectionTestResponse)
@limiter.limit("10/minute")
async def test_database(
    request: Request,
    payload: DatabaseConnectionRequest,
    user: User = Depends(get_current_user),
) -> ConnectionTestResponse:
    cfg = payload.model_dump()
    if payload.source_type == "postgres":
        ok, msg = await pg_conn.test_connection(cfg)
        tables = await pg_conn.list_tables(cfg) if ok else None
    else:
        ok, msg = await mysql_conn.test_connection(cfg)
        tables = await mysql_conn.list_tables(cfg) if ok else None
    return ConnectionTestResponse(ok=ok, message=msg, tables=tables)


@router.post("/database", response_model=DatasetUploadResponse, status_code=201)
async def connect_database(
    bg: BackgroundTasks,
    payload: DatabaseConnectionRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetUploadResponse:
    import json
    cfg_dict = payload.model_dump()
    encrypted = encrypt(json.dumps(cfg_dict))
    dataset = Dataset(
        workspace_id=workspace.id,
        user_id=user.id,
        name=payload.name,
        source_type=payload.source_type,
        connection={"_encrypted": encrypted, "table": payload.table},
        eda_status="pending",
    )
    db.add(dataset)
    await db.commit()
    await db.refresh(dataset)
    bg.add_task(run_eda_pipeline_impl, str(dataset.id))
    return DatasetUploadResponse(dataset_id=dataset.id, status="processing")


@router.post("/api/test", response_model=ConnectionTestResponse)
@limiter.limit("10/minute")
async def test_api(
    request: Request,
    payload: ApiConnectionRequest,
    user: User = Depends(get_current_user),
) -> ConnectionTestResponse:
    cfg = payload.model_dump()
    ok, msg = await api_conn.test_endpoint(cfg)
    return ConnectionTestResponse(ok=ok, message=msg)


@router.post("/api", response_model=DatasetUploadResponse, status_code=201)
async def connect_api(
    bg: BackgroundTasks,
    payload: ApiConnectionRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> DatasetUploadResponse:
    import json
    encrypted = encrypt(json.dumps(payload.model_dump()))
    dataset = Dataset(
        workspace_id=workspace.id,
        user_id=user.id,
        name=payload.name,
        source_type="api",
        connection={"_encrypted": encrypted},
        eda_status="pending",
    )
    db.add(dataset)
    await db.commit()
    await db.refresh(dataset)
    bg.add_task(run_eda_pipeline_impl, str(dataset.id))
    return DatasetUploadResponse(dataset_id=dataset.id, status="processing")


@router.get("/{dataset_id}/preview")
async def preview_dataset(
    dataset_id: uuid.UUID,
    limit: int = 100,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found")

    cap = min(max(limit, 1), 1000)

    # File-based: stream from S3 via the optimised preview path.
    if ds.file_path:
        rows = await etl_service.preview_rows(ds.file_path, limit=cap)
        return {"rows": rows, "row_count_total": ds.row_count}

    # DB / API source: hydrate via the universal loader (bounded by timeout —
    # an unresponsive connector should not hang the request indefinitely).
    try:
        df = await asyncio.wait_for(
            etl_service.load_universal(ds), timeout=PREVIEW_TIMEOUT_S,
        )
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            504, f"Source did not respond within {PREVIEW_TIMEOUT_S}s",
        ) from exc
    except Exception as exc:
        raise HTTPException(503, f"Could not load source: {exc}") from exc
    rows = [etl_service._json_safe(r) for r in df.head(cap).to_dicts()]
    return {"rows": rows, "row_count_total": ds.row_count}


@router.put("/{dataset_id}/cadence")
async def set_cadence(
    dataset_id: uuid.UUID,
    payload: dict,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Set the insights-agent refresh cadence — manual / hourly / daily / weekly."""
    cadence = payload.get("cadence")
    if cadence not in {"manual", "hourly", "daily", "weekly"}:
        raise HTTPException(400, "cadence must be one of: manual, hourly, daily, weekly")
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Dataset not found")
    ds.refresh_cadence = cadence
    await db.commit()
    return {"status": "updated", "cadence": cadence}


@router.post("/{dataset_id}/reprocess", status_code=202)
async def reprocess_dataset(
    bg: BackgroundTasks,
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Re-run the EDA pipeline on an existing dataset (failed or stale)."""
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found")
    # Drop any cached DuckDB connection so the rebuilt EDA sees fresh data.
    query_service.evict_dataset(str(dataset_id))
    ds.eda_status = "pending"
    await db.commit()
    bg.add_task(run_eda_pipeline_impl, str(dataset_id))
    return {"status": "queued", "dataset_id": str(dataset_id)}
