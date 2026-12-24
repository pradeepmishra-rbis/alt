import uuid
from datetime import datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id

DIMENSIONS = 512
S = {"schema": "assistant"}


class Chunk(Base):
    """A passage of the shared knowledge base. Investor files never go in here."""

    __tablename__ = "chunk"
    __table_args__ = (UniqueConstraint("document_code", "ordinal", "embedding_model"), S)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    document_code: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str]
    version: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(40), index=True)
    section: Mapped[str]
    ordinal: Mapped[int]
    audience: Mapped[list[str]] = mapped_column(ARRAY(String))  # roles that may read it
    text: Mapped[str]
    embedding_model: Mapped[str] = mapped_column(String(60))
    embedding: Mapped[list[float]] = mapped_column(Vector(DIMENSIONS))


class PrivateChunk(Base):
    """A passage of one investor's own file, protected by row-level security."""

    __tablename__ = "private_chunk"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    investor_id: Mapped[uuid.UUID] = mapped_column(index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(index=True)
    title: Mapped[str]
    version: Mapped[str] = mapped_column(String(20))
    ordinal: Mapped[int]
    text: Mapped[str]
    embedding: Mapped[list[float]] = mapped_column(Vector(DIMENSIONS))


class AssistantRun(Base):
    __tablename__ = "run"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    user: Mapped[str] = mapped_column(String(120), index=True)
    question: Mapped[str]
    status: Mapped[str] = mapped_column(String(20))  # RUNNING, AWAITING_REVIEW, ANSWERED, ACCEPTED, DISMISSED, FAILED
    model: Mapped[str] = mapped_column(String(60))
    result: Mapped[dict] = mapped_column(JSONB)
    tool_calls: Mapped[list] = mapped_column(JSONB)
    model_calls: Mapped[list] = mapped_column(JSONB, server_default="[]")  # kind, tokens, cost and time of each
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default="0")
    progress: Mapped[list] = mapped_column(JSONB, server_default="[]")  # what the person watches while it runs
    created_at: Mapped[datetime]
    reviewed_at: Mapped[datetime | None]
    review_note: Mapped[str | None]
