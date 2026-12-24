import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id

S = {"schema": "recon"}


class ExternalFile(Base):
    __tablename__ = "external_file"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    filename: Mapped[str]
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(20))  # LOADED, PARTIAL, REJECTED, DUPLICATE
    record_count: Mapped[int]
    loaded_count: Mapped[int]
    control_total: Mapped[Decimal]
    problems: Mapped[list] = mapped_column(JSONB)
    received_at: Mapped[datetime]


class ExternalRecord(Base):
    """One line of a sponsor or bank statement, in canonical form."""

    __tablename__ = "external_record"
    __table_args__ = (UniqueConstraint("source", "external_id"), S)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    source: Mapped[str] = mapped_column(String(10))  # SPONSOR or BANK
    external_id: Mapped[str] = mapped_column(String(80))
    transaction_ref: Mapped[str] = mapped_column(String(64), index=True)
    fund_code: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal]
    value_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")  # ACTIVE, CORRECTED, DISCARDED
    channel: Mapped[str] = mapped_column(String(20))  # API, FILE, CORRECTION
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("recon.external_file.id"))
    received_at: Mapped[datetime]


class Run(Base):
    __tablename__ = "run"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    started_by: Mapped[str] = mapped_column(String(120))
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime]
    cut_offs: Mapped[dict] = mapped_column(JSONB)
    tolerance: Mapped[Decimal]
    checked: Mapped[int]
    matched: Mapped[int]
    in_transit: Mapped[int]
    breaks: Mapped[int]


class Match(Base):
    """How one transaction looked in all five sources during a run."""

    __tablename__ = "match"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recon.run.id"), index=True)
    transaction_id: Mapped[uuid.UUID] = mapped_column(index=True)
    outcome: Mapped[str] = mapped_column(String(20))  # MATCHED, MATCHED_IN_TOLERANCE, IN_TRANSIT, BREAK
    sources: Mapped[dict] = mapped_column(JSONB)


class Break(Base):
    __tablename__ = "break"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("recon.run.id"), index=True)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    fingerprint: Mapped[str] = mapped_column(String(200), index=True)
    type: Mapped[str] = mapped_column(String(30))
    expected: Mapped[Decimal | None]
    actual: Mapped[Decimal | None]
    detail: Mapped[str]
    sources: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20))  # OPEN, PROPOSED, RESOLVED
    action: Mapped[str | None] = mapped_column(String(30))
    note: Mapped[str | None]
    assistant_run_id: Mapped[uuid.UUID | None]
    proposed_by: Mapped[str | None]
    proposed_at: Mapped[datetime | None]
    decided_by: Mapped[str | None]
    decided_at: Mapped[datetime | None]
    opened_at: Mapped[datetime]
