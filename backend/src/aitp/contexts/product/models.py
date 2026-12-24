import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id

S = {"schema": "product"}


class Sponsor(Base):
    __tablename__ = "sponsor"
    __table_args__ = S
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str]


class Fund(Base):
    __tablename__ = "fund"
    __table_args__ = S
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str]
    asset_class: Mapped[str] = mapped_column(String(30))
    sponsor_code: Mapped[str] = mapped_column(ForeignKey("product.sponsor.code"))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    minimum_investment: Mapped[Decimal]
    initial_call_pct: Mapped[Decimal]  # share of the commitment paid at closing
    requires_qualified_purchaser: Mapped[bool]
    risk_level: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))  # OPEN, CLOSED, LIQUIDATING
    window_opens: Mapped[date]
    window_closes: Mapped[date]
    liquidity: Mapped[str]
    lockup_months: Mapped[int]
    units_outstanding: Mapped[Decimal] = mapped_column(Numeric(24, 6))
    summary: Mapped[str]


class NavPoint(Base):
    __tablename__ = "nav"
    __table_args__ = (UniqueConstraint("fund_code", "valuation_date"), S)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    fund_code: Mapped[str] = mapped_column(ForeignKey("product.fund.code"), index=True)
    valuation_date: Mapped[date]
    nav_per_unit: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    published_at: Mapped[datetime]
