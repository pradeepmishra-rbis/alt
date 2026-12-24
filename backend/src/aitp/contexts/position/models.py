import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id


class Position(Base):
    __tablename__ = "position"
    __table_args__ = (UniqueConstraint("investor_account", "fund_code"), {"schema": "position"})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    investor_id: Mapped[uuid.UUID] = mapped_column(index=True)
    investor_account: Mapped[str] = mapped_column(String(20))
    fund_code: Mapped[str] = mapped_column(String(20))
    committed: Mapped[Decimal]
    called: Mapped[Decimal]
    funded: Mapped[Decimal]
    distributed: Mapped[Decimal]
    units: Mapped[Decimal] = mapped_column(Numeric(24, 6))
    updated_at: Mapped[datetime]


class Activity(Base):
    """Every change to a position, in order. The position row is the running total."""

    __tablename__ = "activity"
    __table_args__ = {"schema": "position"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    position_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("position.position.id"), index=True)
    reference: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(20))  # SUBSCRIPTION, CAPITAL_CALL, DISTRIBUTION
    status: Mapped[str] = mapped_column(String(20))  # REQUESTED, POSTED, REFUSED
    amount: Mapped[Decimal]
    commitment_change: Mapped[Decimal]
    units_change: Mapped[Decimal] = mapped_column(Numeric(24, 6))
    nav_per_unit: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    trade_date: Mapped[date]
    requested_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime]
