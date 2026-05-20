"""Report Pydantic schemas."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ReportOptions(BaseModel):
    include_kpis: bool = True
    include_summary: bool = True
    include_insights: bool = True
    include_preview: bool = True


class ReportCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    dataset_id: uuid.UUID | None = None
    dashboard_id: uuid.UUID | None = None
    options: ReportOptions = Field(default_factory=ReportOptions)


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    status: str  # 'generating' | 'done' | 'failed'
    dataset_id: uuid.UUID | None
    dashboard_id: uuid.UUID | None
    pdf_path: str | None
    error: str | None
    created_at: datetime
    completed_at: datetime | None
