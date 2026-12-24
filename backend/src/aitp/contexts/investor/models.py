import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id

S = {"schema": "investor"}


class Investor(Base):
    __tablename__ = "investor"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    legal_name: Mapped[str]
    kind: Mapped[str] = mapped_column(String(20))  # INDIVIDUAL or ENTITY
    email: Mapped[str]
    tax_id: Mapped[str]  # synthetic
    country: Mapped[str] = mapped_column(String(2))
    risk_class: Mapped[str] = mapped_column(String(20))  # CONSERVATIVE, MODERATE, AGGRESSIVE
    annual_income: Mapped[Decimal]
    net_worth: Mapped[Decimal]
    investable_assets: Mapped[Decimal]
    accredited: Mapped[bool]
    accreditation_expires: Mapped[date | None]
    qualified_purchaser: Mapped[bool]
    kyc_status: Mapped[str] = mapped_column(String(20))  # PENDING, VERIFIED, REVIEW (simulated)
    documents_on_file: Mapped[list[str]] = mapped_column(ARRAY(String))
    created_at: Mapped[datetime]


class InvestorAccount(Base):
    __tablename__ = "account"
    __table_args__ = S
    number: Mapped[str] = mapped_column(String(20), primary_key=True)
    investor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("investor.investor.id"), index=True)
    name: Mapped[str]
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")  # ACTIVE or RESTRICTED
    created_at: Mapped[datetime]
