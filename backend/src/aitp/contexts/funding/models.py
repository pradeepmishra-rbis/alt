import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id


class Reservation(Base):
    __tablename__ = "reservation"
    __table_args__ = {"schema": "funding"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    transaction_id: Mapped[uuid.UUID] = mapped_column(unique=True)
    investor_account: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal]
    status: Mapped[str] = mapped_column(String(20))  # REQUESTED, RESERVED, REFUSED, USED, RELEASED
    reason: Mapped[str | None]
    attempts: Mapped[int]
    updated_at: Mapped[datetime]
