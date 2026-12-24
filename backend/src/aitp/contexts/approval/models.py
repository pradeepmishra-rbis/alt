import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from aitp.platform.db import Base, new_id

S = {"schema": "approval"}


class ApprovalRequest(Base):
    __tablename__ = "request"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    transaction_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    amount: Mapped[Decimal]
    required_roles: Mapped[list[str]] = mapped_column(ARRAY(String))
    makers: Mapped[list[str]] = mapped_column(ARRAY(String))
    status: Mapped[str] = mapped_column(String(20))  # OPEN, APPROVED, REJECTED, WITHDRAWN
    created_at: Mapped[datetime]
    decisions: Mapped[list["ApprovalDecision"]] = relationship(order_by="ApprovalDecision.at", lazy="selectin")


class ApprovalDecision(Base):
    __tablename__ = "decision"
    __table_args__ = (UniqueConstraint("request_id", "decided_by"), UniqueConstraint("request_id", "role"), S)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    request_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("approval.request.id"), index=True)
    role: Mapped[str] = mapped_column(String(40))
    decided_by: Mapped[str] = mapped_column(String(120))
    decided_by_name: Mapped[str] = mapped_column(String(120))
    on_behalf_of: Mapped[str | None] = mapped_column(String(120))
    approved: Mapped[bool]
    reason: Mapped[str | None]
    at: Mapped[datetime]


class Delegation(Base):
    __tablename__ = "delegation"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    role: Mapped[str] = mapped_column(String(40))
    from_user: Mapped[str] = mapped_column(String(120))
    to_user: Mapped[str] = mapped_column(String(120), index=True)
    starts: Mapped[date]
    ends: Mapped[date]
