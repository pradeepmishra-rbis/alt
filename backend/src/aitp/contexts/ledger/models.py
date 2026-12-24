import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from aitp.platform.db import Base, new_id


class Account(Base):
    __tablename__ = "account"
    __table_args__ = {"schema": "ledger"}
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str]
    category: Mapped[str] = mapped_column(String(20))
    normal_side: Mapped[str] = mapped_column(String(1))
    floor_zero: Mapped[bool]
    owner: Mapped[str | None] = mapped_column(String(20), index=True)
    currency: Mapped[str] = mapped_column(String(3))
    debits: Mapped[Decimal] = mapped_column(default=Decimal(0))
    credits: Mapped[Decimal] = mapped_column(default=Decimal(0))
    opened_at: Mapped[datetime]

    @property
    def balance(self) -> Decimal:
        net = self.debits - self.credits
        return net if self.normal_side == "D" else -net


class Journal(Base):
    __tablename__ = "journal"
    __table_args__ = (UniqueConstraint("reference", "purpose"), {"schema": "ledger"})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    number: Mapped[int] = mapped_column(BigInteger, Identity(start=100001), unique=True)
    reference: Mapped[str] = mapped_column(String(64), index=True)
    purpose: Mapped[str] = mapped_column(String(60))
    description: Mapped[str]
    currency: Mapped[str] = mapped_column(String(3))
    posting_date: Mapped[date]
    effective_date: Mapped[date]
    posted_at: Mapped[datetime] = mapped_column(index=True)
    reverses_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ledger.journal.id"), unique=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    event_id: Mapped[uuid.UUID]
    correlation_id: Mapped[str] = mapped_column(String(64))
    lines: Mapped[list["JournalLine"]] = relationship(order_by="JournalLine.line_no", lazy="selectin")


class JournalLine(Base):
    __tablename__ = "journal_line"
    __table_args__ = (
        CheckConstraint("amount > 0"),
        CheckConstraint("side IN ('D','C')"),
        {"schema": "ledger"},
    )
    journal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("ledger.journal.id"), primary_key=True)
    line_no: Mapped[int] = mapped_column(primary_key=True)
    account_code: Mapped[str] = mapped_column(ForeignKey("ledger.account.code"), index=True)
    side: Mapped[str] = mapped_column(String(1))
    amount: Mapped[Decimal]


class AdjustmentRequest(Base):
    """A person asks for a reversal or adjustment; a different person approves it."""

    __tablename__ = "adjustment_request"
    __table_args__ = {"schema": "ledger"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(20))  # REVERSAL or ADJUSTMENT
    reference: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str]
    spec: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20))  # REQUESTED, APPROVED, REJECTED
    requested_by: Mapped[str]
    requested_at: Mapped[datetime]
    decided_by: Mapped[str | None]
    decided_at: Mapped[datetime | None]
