"""Dataset + Metric models."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, JsonType


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The cleaned rows, saved at each load. Questions are answered from this copy.
    clean_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Why the last load from the source failed. Empty when it worked.
    source_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    connection: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    schema_info: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    col_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eda_status: Mapped[str] = mapped_column(String(20), default="pending")
    eda_report: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    kpis: Mapped[list[dict[str, Any]] | None] = mapped_column(JsonType, nullable=True)
    cleaning_report: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    # Business rules in the team's own words, given to the AI with every question.
    context_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # {column: {kind, source, hidden}}. Hidden columns never reach a language model.
    sensitive_columns: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    # Current value, change and history of the main measures, refreshed with the data.
    pulse: Mapped[dict[str, Any] | None] = mapped_column(JsonType, nullable=True)
    refresh_cadence: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_refreshed: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_scanned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    metrics: Mapped[list[Metric]] = relationship(
        back_populates="dataset", cascade="all, delete-orphan"
    )


class Metric(Base):
    __tablename__ = "metrics"
    __table_args__ = (UniqueConstraint("dataset_id", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # 'dimension'|'measure'
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    expression: Mapped[str] = mapped_column(Text, nullable=False)
    data_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    grain: Mapped[str | None] = mapped_column(String(20), nullable=True)
    format: Mapped[str | None] = mapped_column(String(20), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    dataset: Mapped[Dataset] = relationship(back_populates="metrics")
