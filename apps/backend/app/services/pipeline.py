"""Load a dataset and work out everything we store about it."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from collections.abc import Awaitable
from datetime import UTC, datetime
from typing import Any, TypeVar

import polars as pl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.services import (
    data_guard,
    eda_service,
    etl_service,
    goal_service,
    insights_service,
    kpi_service,
    metrics_service,
    privacy,
    query_service,
    share_service,
)
from app.services.ai import budget
from app.services.ai import service as ai_service
from app.services.connectors import guard
from app.services.connectors.errors import is_panic
from app.services.profile import build_profile
from app.utils.heavy import heavy_work

logger = logging.getLogger(__name__)
T = TypeVar("T")


class Superseded(Exception):
    """Someone changed the dataset while it was being loaded, so this load must not be saved."""


async def refresh_dataset(db: AsyncSession, ds: Dataset, *, introduce: bool) -> None:
    """Reload the data and update its profile, key figures and pulse.

    The caller sets `eda_status`. `introduce` also writes the AI summary and drafts measures. It is off for
    scheduled refreshes, which should not spend the AI quota. Raises DataUnavailable when the rows cannot be
    read; what was stored before is then still there, and still right.
    """
    budget.charge_to(ds.workspace_id)
    await db.commit()  # lets go of the connection: a source can take minutes, and there are few
    began_with = _state(ds)
    private_before, old_copy = set(privacy.hidden_columns(ds)), ds.clean_path
    new_copy = None
    saved = False
    # Only one source at a time, because its rows wait in memory for their turn to be cleaned.
    turn = guard.loading(ds.workspace_id) if ds.source_type in insights_service.CONNECTED else contextlib.nullcontext()
    # Nothing may reach the database before `_save` has looked, or it would compare our own changes.
    with db.no_autoflush:
        try:
            async with turn:
                fetched = await _explained(ds, etl_service.fetch(ds))  # outside heavy work: it can take minutes
                async with heavy_work():
                    df, report = await _read(ds, fetched)
                    await asyncio.to_thread(privacy.refresh, ds, df)  # before anything is sent to a model, and before the old schema is replaced
                    ds.last_refreshed = datetime.now(UTC)  # also marks copies held by other processes as old
                    ds.clean_path = new_copy = await query_service.save_copy(ds, df)
                    ds.schema_info = etl_service.infer_schema(df)
                    ds.eda_report = await asyncio.to_thread(eda_service.compute_eda, df)
                    ds.row_count, ds.col_count = df.height, df.width
                    await query_service.prime(ds, df)
                    del df  # from here on DuckDB answers, so the next load can have the memory
            ds.source_error = None
            hidden = privacy.hidden_columns(ds)
            # Notes about a private column must not quote its values: they reach the Brief and the summary.
            report["warnings"] = [
                re.sub(r" \([^)]*\)\.$", ".", w) if w.split(":")[0] in hidden else w for w in report["warnings"]
            ]
            ds.cleaning_report = report
            if old_copy and set(hidden) - private_before:
                await share_service.close_links_showing(db, ds, set(hidden) - private_before)
                ds.ai_summary = None  # written before these were private, so it may quote them

            if introduce:
                # Saved before the model is asked for anything: it can take a minute.
                began_with = await _save(db, ds, began_with)
                saved = True
                metrics = await metrics_service.autogenerate_metrics(db, dataset=ds)
            else:
                metrics = await metrics_service.list_metrics(db, ds.id)
            profile = build_profile(ds, metrics)
            ds.kpis = await kpi_service.generate_kpis(ds, profile)
            ds.pulse = await insights_service.compute_pulse(ds, profile)
            await data_guard.check(db, ds, profile, metrics)
            await goal_service.update_all(db, ds, profile)
            began_with = await _save(db, ds, began_with)
            saved = True
            if introduce:
                ds.ai_summary = await ai_service.generate_eda_summary(
                    dataset_name=ds.name, eda_report=ds.eda_report, kpis=ds.kpis,
                    warnings=report["warnings"], hidden=hidden,
                )
                await _save(db, ds, began_with)
        except BaseException as exc:
            if not saved:
                query_service.evict_dataset(str(ds.id))
                await query_service.discard(new_copy)
            if isinstance(exc, etl_service.SAFE_TO_SHOW):  # no turn came, or it is too wide for the query engine
                raise query_service.DataUnavailable(str(exc)) from None
            if is_panic(exc):  # as an Exception, or it would pass every handler above this one
                raise RuntimeError("A fault inside Polars") from exc
            raise
        finally:
            if saved and old_copy != new_copy:
                await query_service.discard(old_copy)
    logger.info("Refreshed %s: %s rows, %s columns", ds.id, ds.row_count, ds.col_count)


async def _read(ds: Dataset, fetched: etl_service.Fetched) -> tuple[pl.DataFrame, dict[str, Any]]:
    df, report = await _explained(ds, etl_service.load_clean(ds, fetched))
    if df.is_empty():
        raise query_service.DataUnavailable("The file has no rows." if ds.file_path else "The source has no rows.")
    return df, report


async def _explained(ds: Dataset, work: Awaitable[T]) -> T:
    try:
        return await work
    except Exception as exc:
        logger.warning("Could not load %s: %s", ds.id, type(exc).__name__, exc_info=exc)
        # Without the cause: an error report shows the variables of every function in it, such as the password.
        raise query_service.DataUnavailable(_reason(ds, exc)) from None


def _reason(ds: Dataset, exc: Exception) -> str:
    """Drivers and web clients put addresses, user names and keys in their messages. Those stay in the log."""
    if isinstance(exc, etl_service.SAFE_TO_SHOW):
        return str(exc)
    if ds.file_path:
        return "This file could not be read. Check that it opens on your computer, then upload it again."
    return "The source could not be read. Check that it is running and that its sign-in details still work."


_State = tuple[str, dict[str, Any], str | None]


def _state(ds: Dataset) -> _State:
    return ds.eda_status, ds.sensitive_columns or {}, ds.clean_path


async def _save(db: AsyncSession, ds: Dataset, expected: _State) -> _State:
    """Commit, unless a column was made private or another load began since this one read the row.

    Without the check, a scheduled refresh could put back the old privacy marks. A load that began and
    ended in between shows only in its copy of the rows.
    """
    now = (await db.execute(
        select(Dataset.eda_status, Dataset.sensitive_columns, Dataset.clean_path)
        .where(Dataset.id == ds.id).with_for_update()
    )).one_or_none()
    if now is None or (now.eda_status, now.sensitive_columns or {}, now.clean_path) != expected:
        raise Superseded("This dataset was changed while it was being loaded.")
    await db.commit()
    return _state(ds)
