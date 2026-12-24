"""Insight + API key schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class InsightResponse(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    kind: str
    severity: str
    narrative: str
    evidence_sql: str | None = None
    evidence_data: dict[str, Any] | None = None
    suggested_action: str | None = None
    dismissed_at: datetime | None = None
    snoozed_until: datetime | None = None
    created_at: datetime
    investigation_id: uuid.UUID | None = None  # the one to open, when somebody has looked into it

    model_config = {"from_attributes": True}


class ApiKeyResponse(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str
    workspace: str | None = None
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class ApiKeyCreatedResponse(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str
    plaintext: str
    created_at: datetime

    model_config = {"from_attributes": True}
