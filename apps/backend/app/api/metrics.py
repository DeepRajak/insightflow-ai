"""Metric CRUD + YAML export endpoints (semantic layer)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_workspace
from app.models.dataset import Dataset, Metric
from app.models.user import Workspace
from app.schemas.metric import MetricCreate, MetricResponse, MetricUpdate
from app.services import metrics_service

router = APIRouter()


async def _ensure_dataset(db: AsyncSession, dataset_id: uuid.UUID, workspace: Workspace) -> Dataset:
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found")
    return ds


@router.get("/sources/{dataset_id}/metrics", response_model=list[MetricResponse])
async def list_metrics(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    await _ensure_dataset(db, dataset_id, workspace)
    metrics = await metrics_service.list_metrics(db, dataset_id)
    return [MetricResponse.model_validate(m) for m in metrics]


@router.post(
    "/sources/{dataset_id}/metrics",
    response_model=MetricResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_metric(
    dataset_id: uuid.UUID,
    payload: MetricCreate,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    await _ensure_dataset(db, dataset_id, workspace)
    try:
        m = await metrics_service.create_metric(
            db, dataset_id=dataset_id, payload=payload.model_dump()
        )
    except Exception as exc:
        raise HTTPException(400, f"Could not create metric: {exc}") from exc
    return MetricResponse.model_validate(m)


@router.put("/metrics/{metric_id}", response_model=MetricResponse)
async def update_metric(
    metric_id: uuid.UUID,
    payload: MetricUpdate,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    # Verify ownership via the parent dataset
    m = await db.get(Metric, metric_id)
    if not m:
        raise HTTPException(404, "Metric not found")
    ds = await db.get(Dataset, m.dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Metric not found")
    updated = await metrics_service.update_metric(
        db, metric_id=metric_id, payload=payload.model_dump(exclude_none=True)
    )
    return MetricResponse.model_validate(updated)


@router.delete("/metrics/{metric_id}")
async def delete_metric(
    metric_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    m = await db.get(Metric, metric_id)
    if not m:
        raise HTTPException(404, "Metric not found")
    ds = await db.get(Dataset, m.dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Metric not found")
    await metrics_service.delete_metric(db, metric_id=metric_id)
    return {"status": "deleted"}


@router.post("/sources/{dataset_id}/metrics/autogenerate", response_model=list[MetricResponse])
async def autogenerate(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    ds = await _ensure_dataset(db, dataset_id, workspace)
    if not ds.schema_info:
        raise HTTPException(400, "Dataset has no schema yet — wait for EDA to finish")
    # Delete existing to allow re-generation
    existing = await metrics_service.list_metrics(db, dataset_id)
    for m in existing:
        await db.delete(m)
    await db.commit()
    metrics = await metrics_service.autogenerate_metrics(
        db, dataset_id=dataset_id, schema_info=ds.schema_info, kpis=ds.kpis or []
    )
    return [MetricResponse.model_validate(m) for m in metrics]


@router.get(
    "/sources/{dataset_id}/metrics/yaml",
    response_class=PlainTextResponse,
    responses={200: {"content": {"text/yaml": {}}}},
)
async def export_yaml(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    await _ensure_dataset(db, dataset_id, workspace)
    metrics = await metrics_service.list_metrics(db, dataset_id)
    return PlainTextResponse(
        metrics_service.metrics_to_yaml(metrics),
        media_type="text/yaml",
    )
