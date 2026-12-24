"""Dataset request/response schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class DatasetUploadResponse(BaseModel):
    dataset_id: uuid.UUID
    status: str
    message: str | None = None


class DataChange(BaseModel):
    severity: Literal["info", "warning", "critical"]
    text: str
    more: int  # other things that changed at the same load


class DatasetListItem(BaseModel):
    id: uuid.UUID
    name: str
    source_type: str
    eda_status: str
    row_count: int | None = None
    col_count: int | None = None
    is_sample: bool = False
    source_error: str | None = None  # why the last load from the source failed
    last_refreshed: datetime | None = None
    newest_date: str | None = None  # last day in the date column
    changed: DataChange | None = None  # the most serious difference found at the last load
    created_at: datetime
    updated_at: datetime


class DatabaseConnectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    source_type: Literal["postgres", "mysql"]
    host: str
    port: int | None = None
    database: str
    username: str
    password: str
    table: str = Field(description="Table name to load into the dataset")


class ApiConnectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    url: str
    method: Literal["GET", "POST"] = "GET"
    headers: dict[str, str] | None = None
    auth_token: str | None = None
    records_path: str | None = Field(
        default=None,
        description="Dot-path to records array if not at root, e.g. 'data.items'",
    )


class ConnectionTestResponse(BaseModel):
    ok: bool
    message: str
    tables: list[str] | None = None


class DatasetDetailResponse(DatasetListItem):
    schema_info: dict[str, Any] | None = None
    eda_report: dict[str, Any] | None = None
    ai_summary: str | None = None
    kpis: list[dict[str, Any]] | None = None
    cleaning_report: dict[str, Any] | None = None
    metrics: list[dict[str, Any]] = []
    context_notes: str | None = None
    refresh_cadence: str | None = None
    pulse: dict[str, Any] | None = None
