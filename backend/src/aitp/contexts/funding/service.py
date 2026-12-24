"""Published interface of Funding Management. The ledger, not this context, knows how much cash there is."""

import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from aitp.contexts.funding.models import Reservation
from aitp.contexts.ledger import accounts as chart
from aitp.platform import clock
from aitp.platform.events import (
    Envelope,
    FundingOutcome,
    JournalSpec,
    LedgerPosted,
    LedgerRejected,
    Line,
    PostJournals,
    ReserveFunds,
    emit,
)
from aitp.platform.messaging import Consumer

consumer = Consumer("funding")


class ReservationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    amount: Decimal
    status: str
    reason: str | None
    attempts: int


def get(session: Session, transaction_id: uuid.UUID) -> ReservationView | None:
    row = session.scalar(select(Reservation).where(Reservation.transaction_id == transaction_id))
    return ReservationView.model_validate(row) if row else None


def _locked(session: Session, event: Envelope) -> Reservation | None:
    return session.scalar(
        select(Reservation).where(Reservation.transaction_id == event.transaction_id).with_for_update()
    )


@consumer.on("ReserveFunds")
def reserve(session: Session, event: Envelope) -> None:
    command: ReserveFunds = event.typed()
    row = _locked(session, event)
    if row is None:
        assert event.transaction_id
        row = Reservation(transaction_id=event.transaction_id, attempts=0)
        session.add(row)
    if row.status in ("RESERVED", "USED"):  # a retry after the reservation already succeeded
        emit(session, "FundingReserved", FundingOutcome(amount=row.amount), aggregate_id=row.id, cause=event)
        return
    row.investor_account, row.amount = command.investor_account, command.amount
    row.status, row.reason, row.updated_at = "REQUESTED", None, clock.now()
    row.attempts += 1
    emit(
        session,
        "PostJournals",
        PostJournals(
            reference=str(event.transaction_id),
            effective_date=clock.today(),
            journals=[
                JournalSpec(
                    purpose="RESERVE",
                    description="Reserve investor cash for subscription",
                    lines=[
                        Line(account=chart.available(command.investor_account), side="D", amount=command.amount),
                        Line(account=chart.reserved(command.investor_account), side="C", amount=command.amount),
                    ],
                )
            ],
        ),
        aggregate_id=row.transaction_id,
        cause=event,
    )


@consumer.on("LedgerPosted")
def posted(session: Session, event: Envelope) -> None:
    payload: LedgerPosted = event.typed()
    row = _locked(session, event)
    if row is None:
        return
    if "RESERVE" in payload.purposes and row.status == "REQUESTED":
        row.status = "RESERVED"
        emit(session, "FundingReserved", FundingOutcome(amount=row.amount), aggregate_id=row.id, cause=event)
    elif "INSTRUCT" in payload.purposes:
        row.status = "USED"
    elif "REVERSE_RESERVE" in payload.purposes:
        row.status = "RELEASED"
    row.updated_at = clock.now()


@consumer.on("LedgerRejected")
def refused(session: Session, event: Envelope) -> None:
    payload: LedgerRejected = event.typed()
    row = _locked(session, event)
    if row is None or "RESERVE" not in payload.purposes or row.status != "REQUESTED":
        return
    row.status, row.reason, row.updated_at = "REFUSED", payload.detail, clock.now()
    emit(
        session,
        "FundingFailed",
        FundingOutcome(amount=row.amount, reason=payload.detail),
        aggregate_id=row.id,
        cause=event,
    )
