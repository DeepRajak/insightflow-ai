"""The measures and dimensions of a dataset, which every answer uses the same way."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.middleware.rate_limit import limiter
from app.models.dataset import Dataset, Metric
from app.models.user import User, Workspace
from app.schemas.metric import MetricCreate, MetricResponse, MetricUpdate
from app.services import audit, metrics_service, query_service
from app.services.ai import budget

router = APIRouter()


async def _ensure_dataset(db: AsyncSession, dataset_id: uuid.UUID, workspace: Workspace) -> Dataset:
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Dataset not found")
    return ds


async def _definition(db: AsyncSession, metric_id: uuid.UUID, workspace: Workspace) -> tuple[Metric, Dataset]:
    m = await db.get(Metric, metric_id)
    ds = await db.get(Dataset, m.dataset_id) if m else None
    if not m or not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Definition not found")
    return m, ds


async def _have_rows(ds: Dataset) -> None:
    """Without them every expression looks broken."""
    try:
        await query_service.get_or_load_duckdb(ds)
    except query_service.DataUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


async def _must_work(ds: Dataset, kind: str, expression: str) -> None:
    await _have_rows(ds)
    problem = await metrics_service.check_expression(ds, kind, expression)
    if problem:
        raise HTTPException(400, f"That expression does not work on this dataset: {problem}")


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
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    ds = await _ensure_dataset(db, dataset_id, workspace)
    await _must_work(ds, payload.kind, payload.expression)
    audit.record(db, workspace.id, user, "metric.created", payload.name, dataset=ds.name, expression=payload.expression)
    try:
        m = await metrics_service.create_metric(
            db, dataset_id=dataset_id, payload=payload.model_dump()
        )
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, f"There is already a definition called {payload.name}.") from exc
    return MetricResponse.model_validate(m)


@router.put("/metrics/{metric_id}", response_model=MetricResponse)
async def update_metric(
    metric_id: uuid.UUID,
    payload: MetricUpdate,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    m, ds = await _definition(db, metric_id, workspace)
    if payload.expression or payload.kind:
        await _must_work(ds, payload.kind or m.kind, payload.expression or m.expression)
    audit.record(
        db, workspace.id, user, "metric.updated", m.name, dataset=ds.name,
        was=m.expression, now=payload.expression or m.expression,
    )
    try:
        updated = await metrics_service.update_metric(
            db, metric_id=metric_id, payload=payload.model_dump(exclude_none=True)
        )
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, f"There is already a definition called {payload.name}.") from exc
    return MetricResponse.model_validate(updated)


@router.delete("/metrics/{metric_id}")
async def delete_metric(
    metric_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    m, ds = await _definition(db, metric_id, workspace)
    audit.record(db, workspace.id, user, "metric.deleted", m.name, dataset=ds.name, expression=m.expression)
    await metrics_service.delete_metric(db, metric_id=metric_id)
    return {"status": "deleted"}


@router.post("/sources/{dataset_id}/metrics/autogenerate", response_model=list[MetricResponse])
@limiter.limit("5/minute")
async def autogenerate(
    request: Request,
    dataset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Replace every definition with a new draft."""
    ds = await _ensure_dataset(db, dataset_id, workspace)
    if not ds.schema_info:
        raise HTTPException(400, "This dataset is still being read. Try again in a moment.")
    if not await budget.has_budget(db, workspace.id):
        raise HTTPException(429, budget.USED_UP)
    await _have_rows(ds)
    budget.charge_to(workspace.id)
    audit.record(db, workspace.id, user, "metric.redrafted", ds.name)
    for m in await metrics_service.list_metrics(db, dataset_id):
        await db.delete(m)
    # Committed together with the new ones, so a failure leaves the old definitions in place.
    await db.flush()
    metrics = await metrics_service.autogenerate_metrics(db, dataset=ds)
    return [MetricResponse.model_validate(m) for m in metrics]


@router.get("/sources/{dataset_id}/metrics/yaml")
async def export_yaml(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _ensure_dataset(db, dataset_id, workspace)
    metrics = await metrics_service.list_metrics(db, dataset_id)
    return {"yaml": metrics_service.metrics_to_yaml(metrics)}
