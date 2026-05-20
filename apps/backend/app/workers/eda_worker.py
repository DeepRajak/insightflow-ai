"""EDA pipeline worker — runs in-process in Profile B (via FastAPI BackgroundTasks).

Profile A would wrap this in a @celery_app.task — see directive §2.6.
"""
from __future__ import annotations

import logging
import uuid

from app.database.session import AsyncSessionLocal
from app.models.dataset import Dataset
from app.services import cleaning_service, eda_service, etl_service, kpi_service, metrics_service
from app.services.ai import service as ai_service

logger = logging.getLogger(__name__)


async def run_eda_pipeline_impl(dataset_id: str) -> None:
    """End-to-end: load → clean → EDA → KPIs → AI summary → metrics autogen."""
    ds_id = uuid.UUID(dataset_id)
    async with AsyncSessionLocal() as db:
        ds = await db.get(Dataset, ds_id)
        if not ds:
            logger.warning("EDA: dataset %s not found", dataset_id)
            return
        try:
            ds.eda_status = "running"
            await db.commit()

            df = await etl_service.load_universal(ds)
            df, cleaning_report = cleaning_service.clean_dataframe(df)
            schema_info = etl_service.infer_schema(df)
            eda_report = eda_service.compute_eda(df)
            domain = kpi_service.detect_domain([c["name"] for c in schema_info["columns"]])
            kpis = kpi_service.generate_kpis(df, domain)

            ai_summary = await ai_service.generate_eda_summary(
                dataset_name=ds.name, eda_report=eda_report, kpis=kpis
            )

            ds.schema_info = schema_info
            ds.eda_report = eda_report
            ds.kpis = kpis
            ds.cleaning_report = cleaning_report
            ds.ai_summary = ai_summary
            ds.row_count = schema_info["row_count"]
            ds.col_count = schema_info["col_count"]
            ds.eda_status = "done"
            await db.commit()

            await metrics_service.autogenerate_metrics(
                db, dataset_id=ds.id, schema_info=schema_info, kpis=kpis
            )
            logger.info("EDA done: dataset=%s rows=%s cols=%s", ds.name, ds.row_count, ds.col_count)

        except Exception as exc:
            logger.exception("EDA failed for dataset %s: %s", dataset_id, exc)
            try:
                await db.rollback()
            except Exception:
                pass
            # Fresh session to ensure the failure status write succeeds even after a flush error.
            async with AsyncSessionLocal() as fresh:
                ds2 = await fresh.get(Dataset, ds_id)
                if ds2:
                    ds2.eda_status = "failed"
                    await fresh.commit()
            raise
