"""SQLAlchemy declarative base + portable column-type helpers.

Models import `JsonType` instead of `JSONB` directly so the in-memory SQLite
test DB compiles (it lacks JSONB). Postgres still gets JSONB at runtime via
the dialect variant.
"""
from sqlalchemy import JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


# Use this everywhere a model column was previously typed `JSONB`.
# At table-create time: Postgres → JSONB; everything else → JSON.
JsonType = JSON().with_variant(JSONB(), "postgresql")
