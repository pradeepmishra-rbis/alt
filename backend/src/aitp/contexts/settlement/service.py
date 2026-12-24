"""Published interface of Settlement Management. Instructions are simulated; no money moves anywhere."""

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from aitp.contexts.ledger import accounts as chart
from aitp.contexts.settlement.models import SettlementInstruction
from aitp.partner.sponsor import SponsorOrder, get_sponsor
from aitp.platform import audit, clock
from aitp.platform.errors import DomainError, NotFound
from aitp.platform.events import (
    Envelope,
    JournalSpec,
    LedgerPosted,
    Line,
    PostJournals,
    SendSettlementInstruction,
    SettlementConfirmed,
    SettlementFailed,
    SettlementInitiated,
    emit,
)
from aitp.platform.messaging import Consumer

consumer = Consumer("settlement")


class SponsorReply(BaseModel):
    """Canonical form of a sponsor's answer, whichever channel it came through."""

    model_config = ConfigDict(extra="forbid")
    instruction_id: uuid.UUID
    status: Literal["CONFIRMED", "REJECTED"]
    amount: Decimal = Field(default=Decimal(0), ge=0)
    sponsor_reference: str = Field(max_length=60)
    reason: str | None = Field(default=None, max_length=500)


def _by_transaction(session: Session, transaction_id, lock: bool = False) -> SettlementInstruction | None:
    query = select(SettlementInstruction).where(SettlementInstruction.transaction_id == transaction_id)
    return session.scalar(query.with_for_update() if lock else query)


@consumer.on("SendSettlementInstruction")
def prepare(session: Session, event: Envelope) -> None:
    command: SendSettlementInstruction = event.typed()
    assert event.transaction_id
    row = _by_transaction(session, event.transaction_id, lock=True)
    if row is None:
        row = SettlementInstruction(
            id=uuid.uuid4(),
            transaction_id=event.transaction_id,
            fund_code=command.fund_code,
            investor_account=command.investor_account,
            amount=command.amount,
            commitment=command.commitment,
            status="PREPARED",
            instructed_by=command.instructed_by,
            created_at=clock.now(),
        )
        session.add(row)
    # On a retry the ledger answers "already posted", which leads to a repeat send under the same ID.
    emit(
        session,
        "PostJournals",
        PostJournals(
            reference=str(row.transaction_id),
            effective_date=clock.today(),
            journals=[
                JournalSpec(
                    purpose="INSTRUCT",
                    description="Move reserved cash to sponsor payable",
                    lines=[
                        Line(account=chart.reserved(row.investor_account), side="D", amount=row.amount),
                        Line(account=chart.payable(row.fund_code), side="C", amount=row.amount),
                    ],
                )
            ],
        ),
        aggregate_id=row.id,
        cause=event,
    )


@consumer.on("LedgerPosted")
def send(session: Session, event: Envelope) -> None:
    payload: LedgerPosted = event.typed()
    if payload.purposes != ["INSTRUCT"]:
        return
    row = _by_transaction(session, event.transaction_id, lock=True)
    if row is None or row.status not in ("PREPARED", "SENT"):
        return
    get_sponsor().submit(
        SponsorOrder(
            instruction_id=row.id,
            transaction_id=row.transaction_id,
            fund_code=row.fund_code,
            investor_account=row.investor_account,
            amount=row.amount,
            commitment=row.commitment,
        )
    )
    first = row.status == "PREPARED"
    row.status, row.sent_at = "SENT", row.sent_at or clock.now()
    if first:
        emit(
            session,
            "SettlementInitiated",
            SettlementInitiated(instruction_id=row.id, amount=row.amount),
            aggregate_id=row.id,
            cause=event,
        )


def record_reply(session: Session, reply: SponsorReply, channel: str) -> dict:
    """Store a sponsor's answer. A repeated answer is counted and published again but changes nothing.

    Publishing the repeat is deliberate: downstream consumers must cope with it.
    """
    row = session.get(SettlementInstruction, reply.instruction_id, with_for_update=True)
    if row is None:
        raise NotFound("Unknown instruction")
    if row.status == "PREPARED":
        raise DomainError("This instruction has not been sent yet")
    row.confirmations_received += 1
    repeat = row.status != "SENT"
    if repeat:
        same = row.sponsor_reference == reply.sponsor_reference and (row.confirmed_amount or 0) == reply.amount
        if not same:
            raise DomainError("A different answer is already recorded for this instruction", code="reply_conflict")
    else:
        if reply.status == "CONFIRMED" and not 0 < reply.amount <= row.amount:
            raise DomainError("Confirmed amount must be above zero and no more than the instructed amount")
        row.confirmed_amount, row.sponsor_reference, row.reason = reply.amount, reply.sponsor_reference, reply.reason
        row.confirmed_at = clock.now()
        row.status = (
            "REJECTED" if reply.status == "REJECTED" else "CONFIRMED" if reply.amount == row.amount else "PARTIAL"
        )
    audit.record(
        session,
        f"transaction:{row.transaction_id}",
        "sponsor",
        "partner",
        "settlement.reply",
        status=row.status,
        amount=reply.amount,
        channel=channel,
        repeat=repeat,
    )
    if reply.status == "REJECTED":
        emit(
            session,
            "SettlementFailed",
            SettlementFailed(instruction_id=row.id, reason=reply.reason or "Rejected by the sponsor"),
            aggregate_id=row.id,
            transaction_id=row.transaction_id,
        )
    else:
        emit(
            session,
            "SettlementConfirmed",
            SettlementConfirmed(
                instruction_id=row.id,
                instructed=row.amount,
                confirmed=reply.amount,
                sponsor_reference=reply.sponsor_reference,
            ),
            aggregate_id=row.id,
            transaction_id=row.transaction_id,
        )
    return {"instruction_id": row.id, "status": row.status, "repeat": repeat}


def get(session: Session, transaction_id: uuid.UUID) -> dict | None:
    row = _by_transaction(session, transaction_id)
    if row is None:
        return None
    return {
        k: getattr(row, k)
        for k in (
            "id",
            "status",
            "amount",
            "commitment",
            "confirmed_amount",
            "sponsor_reference",
            "reason",
            "instructed_by",
            "created_at",
            "sent_at",
            "confirmed_at",
            "confirmations_received",
        )
    }
