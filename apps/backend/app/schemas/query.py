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
    # Answer as soon as the SQL has run. If evidence.wording is then "pending", ask for the final
    # sentence at /queries/{query_id}/wording.
    staged: bool = False


class AIQueryResponse(BaseModel):
    query_id: uuid.UUID
    sql: str
    chart_type: str
    chart_config: dict[str, Any]
    insight: str
    followups: list[str]
    result_data: dict[str, Any]
    cache_hit: bool = False
    execution_ms: int | None = None
    provider: str | None = None
    evidence: dict[str, Any] | None = None
    is_verified: bool = False
    suggest_investigation: bool = False


class AskedQuestion(AIQueryResponse):
    question: str
    asked_at: datetime


class AIUsage(BaseModel):
    """Calls to an AI model counted towards the workspace's daily limit. A question takes one or two."""

    used: int
    limit: int
    resets_at: datetime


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
    cache_hit: bool
    is_pinned: bool
    evidence: dict[str, Any] | None = None
    verified_at: datetime | None = None
    execution_ms: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
