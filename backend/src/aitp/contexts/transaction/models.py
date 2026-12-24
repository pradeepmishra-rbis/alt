import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, ForeignKey, Identity, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id

S = {"schema": "txn"}


class Subscription(Base):
    __tablename__ = "subscription"
    __table_args__ = S
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    reference: Mapped[str] = mapped_column(String(20), unique=True)
    investor_id: Mapped[uuid.UUID] = mapped_column(index=True)
    investor_account: Mapped[str] = mapped_column(String(20))
    fund_code: Mapped[str] = mapped_column(String(20), index=True)
    commitment: Mapped[Decimal]
    amount_due: Mapped[Decimal]
    settled_amount: Mapped[Decimal | None]
    settled_commitment: Mapped[Decimal | None]
    currency: Mapped[str] = mapped_column(String(3))
    agreement_signed: Mapped[bool]
    makers: Mapped[list[str]] = mapped_column(ARRAY(String))  # everyone who prepared or submitted it
    state: Mapped[str] = mapped_column(String(30), index=True)
    origin_state: Mapped[str | None] = mapped_column(String(30))  # set only while in EXCEPTION
    status_reason: Mapped[str | None]
    undo_status: Mapped[str] = mapped_column(String(20), default="NONE")  # NONE, PENDING, COMPLETE
    touched_by_hand: Mapped[bool] = mapped_column(default=False)
    evaluation_attempts: Mapped[int] = mapped_column(default=0)
    partial_proposed_by: Mapped[str | None]
    cancel_requested_by: Mapped[str | None]
    deadline_at: Mapped[datetime | None] = mapped_column(index=True)
    deadline_action: Mapped[str | None] = mapped_column(String(30))
    version: Mapped[int] = mapped_column()
    created_at: Mapped[datetime]
    submitted_at: Mapped[datetime | None]
    settled_at: Mapped[datetime | None]
    updated_at: Mapped[datetime]
    correlation_id: Mapped[str] = mapped_column(String(64))

    __mapper_args__ = {"version_id_col": version}


class StateChange(Base):
    __tablename__ = "state_change"
    __table_args__ = S
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    transaction_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("txn.subscription.id"), index=True)
    from_state: Mapped[str | None] = mapped_column(String(30))
    to_state: Mapped[str] = mapped_column(String(30))
    trigger: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(120))
    actor_name: Mapped[str] = mapped_column(String(120))
    reason: Mapped[str | None]
    at: Mapped[datetime]


class AllowedTransition(Base):
    __tablename__ = "allowed_transition"
    __table_args__ = S
    from_state: Mapped[str] = mapped_column(String(30), primary_key=True)
    to_state: Mapped[str] = mapped_column(String(30), primary_key=True)
