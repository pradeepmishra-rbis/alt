import uuid
from datetime import datetime

from sqlalchemy import String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id


class EligibilityDecision(Base):
    """Append-only. A new evaluation adds a row and never changes an old one."""

    __tablename__ = "decision"
    __table_args__ = {"schema": "eligibility"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    transaction_id: Mapped[uuid.UUID] = mapped_column(index=True)
    rule_set: Mapped[str] = mapped_column(String(20))
    approved: Mapped[bool]
    results: Mapped[list] = mapped_column(JSONB)
    inputs: Mapped[dict] = mapped_column(JSONB)
    decided_at: Mapped[datetime]
