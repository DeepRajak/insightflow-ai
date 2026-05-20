"""Query request/response schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AIQueryRequest(BaseModel):
    dataset_id: uuid.UUID
    question: str = Field(min_length=1, max_length=2000)
    conversation_history: list[dict[str, Any]] | None = None


class AIQueryResponse(BaseModel):
    query_id: uuid.UUID
    sql: str
    chart_type: str
    chart_config: dict[str, Any]
    insight: str
    followups: list[str]
    result_data: dict[str, Any]
    confidence: float | None = None
    cache_hit: bool = False
    execution_ms: int | None = None
    provider: str | None = None


class SQLQueryRequest(BaseModel):
    dataset_id: uuid.UUID
    sql: str = Field(min_length=1, max_length=20000)


class SQLQueryResponse(BaseModel):
    query_id: uuid.UUID
    result_data: dict[str, Any]
    execution_ms: int


class QueryHistoryItem(BaseModel):
    id: uuid.UUID
    type: str
    provider: str | None = None
    input_text: str | None = None
    generated_sql: str | None = None
    chart_config: dict[str, Any] | None = None
    ai_insight: str | None = None
    confidence: float | None = None
    cache_hit: bool
    is_pinned: bool
    created_at: datetime

    model_config = {"from_attributes": True}
