import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id


class SettlementInstruction(Base):
    __tablename__ = "instruction"
    __table_args__ = {"schema": "settlement"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    transaction_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    fund_code: Mapped[str] = mapped_column(String(20))
    investor_account: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal]
    commitment: Mapped[Decimal]
    confirmed_amount: Mapped[Decimal | None]
    sponsor_reference: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20))  # PREPARED, SENT, CONFIRMED, PARTIAL, REJECTED
    reason: Mapped[str | None]
    instructed_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime]
    sent_at: Mapped[datetime | None]
    confirmed_at: Mapped[datetime | None]
    confirmations_received: Mapped[int] = mapped_column(default=0)
