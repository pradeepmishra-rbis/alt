"""Tables shared by every context: messaging, audit, idempotency and alerts."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Identity, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id

S = {"schema": "platform"}


class Outbox(Base):
    __tablename__ = "outbox"
    __table_args__ = (Index("ix_outbox_unpublished", "id", postgresql_where="published_at IS NULL"), S)
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    envelope: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime]
    published_at: Mapped[datetime | None]


class Inbox(Base):
    __tablename__ = "inbox"
    __table_args__ = S
    consumer: Mapped[str] = mapped_column(String(60), primary_key=True)
    event_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(80))
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    processed_at: Mapped[datetime]
    duplicates_ignored: Mapped[int] = mapped_column(default=0)
    last_duplicate_at: Mapped[datetime | None]


class DeadLetter(Base):
    __tablename__ = "dead_letter"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    consumer: Mapped[str] = mapped_column(String(60))
    event_id: Mapped[uuid.UUID]
    event_type: Mapped[str] = mapped_column(String(80))
    transaction_id: Mapped[uuid.UUID | None]
    envelope: Mapped[dict] = mapped_column(JSONB)
    error: Mapped[str]
    attempts: Mapped[int]
    failed_at: Mapped[datetime]
    replayed_at: Mapped[datetime | None]
    replayed_by: Mapped[str | None]


class AuditRecord(Base):
    """Each stream (one transaction, one user, one run) is a hash chain, so an altered row is detectable."""

    __tablename__ = "audit"
    __table_args__ = (UniqueConstraint("stream", "seq"), S)
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    stream: Mapped[str] = mapped_column(String(120))
    seq: Mapped[int]
    at: Mapped[datetime] = mapped_column(index=True)
    actor: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(60))
    action: Mapped[str] = mapped_column(String(80), index=True)
    detail: Mapped[dict] = mapped_column(JSONB)
    correlation_id: Mapped[str] = mapped_column(String(64))
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class IdempotencyRecord(Base):
    __tablename__ = "idempotency"
    __table_args__ = S
    principal: Mapped[str] = mapped_column(String(120), primary_key=True)
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime]


class Alert(Base):
    __tablename__ = "alert"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    severity: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(40))
    message: Mapped[str]
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    raised_at: Mapped[datetime]
    acknowledged_at: Mapped[datetime | None]
    acknowledged_by: Mapped[str | None]
