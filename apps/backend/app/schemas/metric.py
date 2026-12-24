"""Metric request/response schemas."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class MetricCreate(BaseModel):
    kind: Literal["dimension", "measure"]
    name: str = Field(min_length=1, max_length=100)
    expression: str = Field(min_length=1, max_length=2000)
    data_type: str | None = Field(default=None, max_length=20)
    grain: str | None = Field(default=None, max_length=20)
    format: str | None = Field(default=None, max_length=20)
    description: str | None = None


class MetricUpdate(BaseModel):
    kind: Literal["dimension", "measure"] | None = None
    name: str | None = Field(default=None, min_length=1, max_length=100)
    expression: str | None = Field(default=None, min_length=1, max_length=2000)
    data_type: str | None = Field(default=None, max_length=20)
    grain: str | None = Field(default=None, max_length=20)
    format: str | None = Field(default=None, max_length=20)
    description: str | None = None


class MetricResponse(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    kind: str
    name: str
    expression: str
    data_type: str | None = None
    grain: str | None = None
    format: str | None = None
    description: str | None = None
    is_active: bool

    model_config = {"from_attributes": True}
