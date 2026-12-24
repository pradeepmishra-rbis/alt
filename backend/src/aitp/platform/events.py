"""Message envelope and the typed payload of every command and event."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from aitp.platform import clock
from aitp.platform.models import Outbox
from aitp.platform.telemetry import correlation_id, trace_headers


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Line(Payload):
    account: str
    side: Literal["D", "C"]
    amount: Decimal = Field(gt=0)


class JournalSpec(Payload):
    purpose: str
    description: str
    lines: list[Line] = []
    reverses_purpose: str | None = None


# Commands ask for something.
class EvaluateEligibility(Payload):
    attempt: int


class ReserveFunds(Payload):
    investor_account: str
    amount: Decimal


class RequestApproval(Payload):
    amount: Decimal
    makers: list[str]


class PostJournals(Payload):
    reference: str
    journals: list[JournalSpec]
    currency: str = "USD"
    effective_date: date


class SendSettlementInstruction(Payload):
    amount: Decimal
    commitment: Decimal
    fund_code: str
    investor_account: str
    instructed_by: str


# Events say what happened.
class InvestorCreated(Payload):
    investor_id: uuid.UUID


class InvestmentProductCreated(Payload):
    fund_code: str


class SubscriptionSubmitted(Payload):
    pass


class EligibilityOutcome(Payload):
    decision_id: uuid.UUID
    failed_rules: list[str] = []


class FundingOutcome(Payload):
    amount: Decimal
    reason: str | None = None


class ApprovalRequested(Payload):
    request_id: uuid.UUID
    required_roles: list[str]


class ApprovalOutcome(Payload):
    request_id: uuid.UUID
    decided_by: str
    reason: str | None = None


class SettlementInitiated(Payload):
    instruction_id: uuid.UUID
    amount: Decimal


class SettlementConfirmed(Payload):
    instruction_id: uuid.UUID
    instructed: Decimal
    confirmed: Decimal
    sponsor_reference: str


class SettlementFailed(Payload):
    instruction_id: uuid.UUID
    reason: str


class LedgerPosted(Payload):
    reference: str
    purposes: list[str]
    journal_ids: list[uuid.UUID]
    already_posted: bool = False


class LedgerRejected(Payload):
    reference: str
    purposes: list[str]
    reason: str
    detail: str


class TransactionSettled(Payload):
    amount: Decimal
    commitment: Decimal
    fund_code: str
    investor_id: uuid.UUID
    investor_account: str
    trade_date: date


class PositionUpdated(Payload):
    position_id: uuid.UUID
    kind: str


class TransactionReconciled(Payload):
    run_id: uuid.UUID


class ReconciliationCompleted(Payload):
    run_id: uuid.UUID
    matched: int
    breaks: int


class ReconciliationExceptionRaised(Payload):
    break_id: uuid.UUID
    break_type: str


class ProcessingFailed(Payload):
    consumer: str
    failed_type: str
    error: str


COMMANDS: dict[str, type[Payload]] = {
    c.__name__: c for c in (EvaluateEligibility, ReserveFunds, RequestApproval, PostJournals, SendSettlementInstruction)
}
EVENTS: dict[str, type[Payload]] = {
    "EligibilityValidated": EligibilityOutcome,
    "EligibilityRejected": EligibilityOutcome,
    "FundingReserved": FundingOutcome,
    "FundingFailed": FundingOutcome,
    "TransactionApproved": ApprovalOutcome,
    "TransactionRejected": ApprovalOutcome,
    **{
        c.__name__: c
        for c in (
            InvestorCreated,
            InvestmentProductCreated,
            SubscriptionSubmitted,
            ApprovalRequested,
            SettlementInitiated,
            SettlementConfirmed,
            SettlementFailed,
            LedgerPosted,
            LedgerRejected,
            TransactionSettled,
            PositionUpdated,
            TransactionReconciled,
            ReconciliationCompleted,
            ReconciliationExceptionRaised,
            ProcessingFailed,
        )
    },
}


class Envelope(BaseModel):
    event_id: uuid.UUID
    event_type: str
    kind: Literal["command", "event"]
    schema_version: int = 1
    correlation_id: str
    causation_id: str | None = None
    transaction_id: uuid.UUID | None = None
    aggregate_id: str
    occurred_at: datetime
    payload: dict
    headers: dict[str, str] = {}

    def typed(self):
        return {**COMMANDS, **EVENTS}[self.event_type].model_validate(self.payload)


def _correlation(session: Session, transaction_id: uuid.UUID | None, cause: Envelope | None) -> str:
    """One ID for a transaction's whole life, even though many requests move it forward."""
    if cause:
        return cause.correlation_id
    first = transaction_id and session.scalar(
        select(Outbox.envelope["correlation_id"].astext)
        .where(Outbox.transaction_id == transaction_id)
        .order_by(Outbox.id)
        .limit(1)
    )
    return first or correlation_id.get() or uuid.uuid4().hex


def emit(
    session: Session,
    event_type: str,
    payload: Payload,
    *,
    aggregate_id: object,
    transaction_id: uuid.UUID | None = None,
    cause: Envelope | None = None,
) -> Envelope:
    """Put a message in the outbox. It leaves the database only if the caller's transaction commits."""
    expected = {**COMMANDS, **EVENTS}[event_type]
    if not isinstance(payload, expected):
        raise TypeError(f"{event_type} needs {expected.__name__}")
    envelope = Envelope(
        event_id=uuid.uuid4(),
        event_type=event_type,
        kind="command" if event_type in COMMANDS else "event",
        correlation_id=_correlation(session, transaction_id, cause),
        causation_id=str(cause.event_id) if cause else None,
        transaction_id=transaction_id or (cause.transaction_id if cause else None),
        aggregate_id=str(aggregate_id),
        occurred_at=clock.now(),
        payload=payload.model_dump(mode="json"),
        headers=trace_headers(),
    )
    session.add(
        Outbox(
            event_id=envelope.event_id,
            event_type=event_type,
            transaction_id=envelope.transaction_id,
            envelope=envelope.model_dump(mode="json"),
            created_at=envelope.occurred_at,
        )
    )
    return envelope
