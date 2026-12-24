"""What goes in and out of the PDF routes."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints


class ReportCreateRequest(BaseModel):
    """A finished investigation. Without a name the PDF takes its title."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)] | None = None
    investigation_id: uuid.UUID | None = None  # the route says in a sentence what is missing


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    status: str  # 'generating' | 'done' | 'failed'
    dataset_id: uuid.UUID | None
    dashboard_id: uuid.UUID | None
    investigation_id: uuid.UUID | None  # none on the PDF of a dataset, which older versions could make
    pdf_path: str | None
    error: str | None
    created_at: datetime
    completed_at: datetime | None
