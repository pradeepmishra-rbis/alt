"""Published interface of Transaction Management, and the saga that drives a subscription."""

import uuid
from datetime import timedelta
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from aitp.config import get_settings
from aitp.contexts.approval import service as approval
from aitp.contexts.eligibility import service as eligibility
from aitp.contexts.funding import service as funding
from aitp.contexts.investor import service as investor
from aitp.contexts.ledger import accounts as chart
from aitp.contexts.ledger import service as ledger
from aitp.contexts.product import service as product
from aitp.contexts.settlement import service as settlement
from aitp.contexts.transaction.models import StateChange, Subscription
from aitp.contexts.transaction.state_machine import TERMINAL, State, Transition, find
from aitp.platform import audit, clock
from aitp.platform.errors import Conflict, DomainError, Forbidden, NotFound
from aitp.platform.events import (
    Envelope,
    EvaluateEligibility,
    FundingOutcome,
    JournalSpec,
    LedgerPosted,
    LedgerRejected,
    Line,
    PostJournals,
    ProcessingFailed,
    ReconciliationExceptionRaised,
    RequestApproval,
    ReserveFunds,
    SendSettlementInstruction,
    SettlementConfirmed,
    SettlementFailed,
    SubscriptionSubmitted,
    TransactionSettled,
    emit,
)
from aitp.platform.messaging import Consumer
from aitp.platform.models import Alert
from aitp.platform.security import SYSTEM, Principal, Role
from aitp.platform.telemetry import TRANSITIONS, correlation_id

consumer = Consumer("transaction")
CENT = Decimal("0.01")
# States where the workflow is mid-step. A cancel request waits for the next state that allows it.
IN_MOTION = {
    State.SUBMITTED,
    State.ELIGIBILITY_PENDING,
    State.ELIGIBILITY_APPROVED,
    State.FUNDING_PENDING,
    State.FUNDING_RESERVED,
}


class NewSubscription(BaseModel):
    investor_id: uuid.UUID
    investor_account: str = Field(max_length=20)
    fund_code: str = Field(max_length=20)
    commitment: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    agreement_signed: bool = False


# Reading


def _load(session: Session, transaction_id: uuid.UUID | None, lock: bool = False) -> Subscription:
    query = select(Subscription).where(Subscription.id == transaction_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = session.scalar(query)
    if row is None:
        raise NotFound("No such transaction")
    return row


def view(row: Subscription) -> dict:
    fields = (
        "id",
        "reference",
        "investor_id",
        "investor_account",
        "fund_code",
        "commitment",
        "amount_due",
        "settled_amount",
        "settled_commitment",
        "currency",
        "agreement_signed",
        "makers",
        "state",
        "origin_state",
        "status_reason",
        "undo_status",
        "touched_by_hand",
        "partial_proposed_by",
        "cancel_requested_by",
        "deadline_at",
        "deadline_action",
        "created_at",
        "submitted_at",
        "settled_at",
        "updated_at",
        "correlation_id",
    )
    return {f: getattr(row, f) for f in fields}


def get(session: Session, transaction_id: uuid.UUID) -> dict:
    return view(_load(session, transaction_id))


def find_by_reference(session: Session, reference: str) -> dict | None:
    row = session.scalar(select(Subscription).where(Subscription.reference == reference.upper()))
    return view(row) if row else None


def search(
    session: Session,
    *,
    states: list[str] | None = None,
    fund_code: str | None = None,
    investor_id: uuid.UUID | None = None,
    text_query: str | None = None,
    minimum: Decimal | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict], int]:
    query = select(Subscription)
    if states:
        query = query.where(Subscription.state.in_(states))
    if fund_code:
        query = query.where(Subscription.fund_code == fund_code)
    if investor_id:
        query = query.where(Subscription.investor_id == investor_id)
    if minimum:
        query = query.where(Subscription.commitment >= minimum)
    if text_query:
        term = text_query.strip()
        people = [i for i, n in investor.names(session).items() if term.lower() in n.lower()]
        query = query.where(
            Subscription.reference.icontains(term, autoescape=True)
            | Subscription.investor_account.icontains(term, autoescape=True)
            | Subscription.investor_id.in_(people)
        )
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(Subscription.created_at.desc()).limit(min(limit, 200)).offset(offset))
    return [view(r) for r in rows], total


def list_all(session: Session) -> list[dict]:
    return [view(r) for r in session.scalars(select(Subscription))]


def timeline(session: Session, transaction_id: uuid.UUID) -> list[dict]:
    rows = session.scalars(
        select(StateChange).where(StateChange.transaction_id == transaction_id).order_by(StateChange.id)
    )
    return [
        {k: getattr(r, k) for k in ("from_state", "to_state", "trigger", "actor", "actor_name", "reason", "at")}
        for r in rows
    ]


def in_state(session: Session, state: State) -> list[dict]:
    rows = session.scalars(select(Subscription).where(Subscription.state == state).order_by(Subscription.settled_at))
    return [view(r) for r in rows]


def committed_totals(session: Session, investor_id: uuid.UUID, exclude: uuid.UUID) -> dict[str, Decimal]:
    """Commitments per fund, counting everything that is not rejected, cancelled or failed."""
    dead = [State.REJECTED, State.CANCELLED, State.FAILED, State.DRAFT, State.ELIGIBILITY_REJECTED]
    rows = session.execute(
        select(
            Subscription.fund_code, func.sum(func.coalesce(Subscription.settled_commitment, Subscription.commitment))
        )
        .where(Subscription.investor_id == investor_id, Subscription.id != exclude, Subscription.state.not_in(dead))
        .group_by(Subscription.fund_code)
    ).all()
    return dict(rows)


# Moving


def _apply(
    session: Session, row: Subscription, trigger: str, actor: Principal = SYSTEM, reason: str | None = None
) -> Transition:
    """The only place a state changes."""
    source = State(row.state)
    origin = State(row.origin_state) if row.origin_state else None
    step = find(source, trigger, origin)
    if step is None:
        raise Conflict(
            f"A transaction in {source} cannot {trigger.replace('_', ' ')}",
            code="invalid_transition",
            state=source.value,
        )
    if actor is SYSTEM:
        if not step.system:
            raise Forbidden("This step needs a person")
    else:
        if not actor.has(*step.roles):
            raise Forbidden("Your role does not allow this step", needed=sorted(step.roles))
        row.touched_by_hand = row.touched_by_hand or trigger in ("retry", "re_evaluate", "abandon")
    _guard(session, row, step)

    row.origin_state = source.value if step.target is State.EXCEPTION else None
    row.state, row.status_reason, row.updated_at = step.target.value, reason, clock.now()
    if step.target is State.EXCEPTION:
        row.touched_by_hand = True
    _set_deadline(row)
    at = clock.now()
    session.add(
        StateChange(
            transaction_id=row.id,
            from_state=source.value,
            to_state=step.target.value,
            trigger=trigger,
            actor=actor.subject,
            actor_name=actor.name,
            reason=reason,
            at=at,
        )
    )
    audit.record(
        session,
        f"transaction:{row.id}",
        actor.subject,
        actor.role or "system",
        "transaction.moved",
        from_state=source.value,
        to_state=step.target.value,
        trigger=trigger,
        reason=reason,
    )
    session.flush()
    TRANSITIONS.labels(source.value, step.target.value).inc()
    return step


def _guard(session: Session, row: Subscription, step: Transition) -> None:
    settings = get_settings()
    if step.trigger == "submit":
        fund = product.get(session, row.fund_code)
        if not fund.window_open:
            raise DomainError("The subscription window is not open", code="window_closed")
        if row.commitment < fund.minimum_investment:
            raise DomainError(f"The minimum investment is ${fund.minimum_investment:,.0f}", code="below_minimum")
        if not row.agreement_signed:
            raise DomainError("Sign the subscription agreement first", code="agreement_missing")
    elif step.trigger == "instruct":
        decision = eligibility.latest(session, row.id)
        if not decision or not decision["approved"]:
            raise DomainError("There is no passing eligibility decision", code="not_eligible")
        if decision["decided_at"] < clock.now() - timedelta(days=settings.eligibility_valid_days):
            raise DomainError("The eligibility decision is out of date", code="eligibility_expired")
        if not approval.is_fully_approved(session, row.id):
            raise DomainError("Required approvals are missing", code="not_approved")
        held = funding.get(session, row.id)
        if not held or held.status != "RESERVED":
            raise DomainError("The cash reservation is not active", code="not_funded")
    elif step.trigger in ("settled", "partial_settled"):
        if not approval.is_fully_approved(session, row.id):
            raise DomainError("Required approvals are missing", code="not_approved")
        if ledger.amount_posted(session, str(row.id), "SETTLE_CASH") != row.settled_amount:
            raise DomainError("The ledger does not show this settlement", code="not_posted")
    elif step.trigger == "abandon":
        reply = settlement.get(session, row.id)
        if reply and reply["status"] in ("CONFIRMED", "PARTIAL"):
            raise DomainError("The sponsor has confirmed, so this can no longer be abandoned", code="confirmed")


def _set_deadline(row: Subscription) -> None:
    s, now = get_settings(), clock.now()
    state, action = State(row.state), None
    at = None
    if state is State.DRAFT:
        at, action = now + timedelta(days=s.draft_expiry_days), "cancel"
    elif state is State.ELIGIBILITY_REJECTED:
        at, action = now + timedelta(days=30), "close"
    elif state in (State.ELIGIBILITY_PENDING, State.FUNDING_PENDING):
        at, action = now + timedelta(minutes=15), "raise_exception"
    elif state is State.APPROVAL_PENDING:
        at, action = clock.add_business_days(now, s.approval_escalation_business_days), "escalate"
    elif state is State.SETTLEMENT_PENDING:
        at, action = clock.add_business_days(now, s.settlement_timeout_business_days), "raise_exception"
    elif state is State.EXCEPTION and row.origin_state == State.FUNDING_PENDING:
        at, action = clock.add_business_days(now, s.funding_window_business_days), "abandon"
    row.deadline_at, row.deadline_action = at, action


def alert(session: Session, row_id: uuid.UUID | None, category: str, message: str, severity: str = "medium") -> None:
    session.add(
        Alert(severity=severity, category=category, message=message, transaction_id=row_id, raised_at=clock.now())
    )


# What people do


def create(session: Session, data: NewSubscription, actor: Principal) -> dict:
    actor.require(Role.INVESTOR, Role.OPS_ANALYST)
    if not actor.may_see_investor(data.investor_id):
        raise NotFound("No such investor")
    owner = investor.get(session, data.investor_id)
    if data.investor_account not in {a["number"] for a in owner.accounts}:
        raise DomainError("That account does not belong to this investor")
    fund = product.get(session, data.fund_code)
    number = session.scalar(text("SELECT nextval('txn.reference_seq')"))
    now = clock.now()
    row = Subscription(
        id=uuid.uuid4(),
        reference=f"SUB-{number}",
        investor_id=data.investor_id,
        investor_account=data.investor_account,
        fund_code=fund.code,
        commitment=data.commitment,
        amount_due=(data.commitment * fund.initial_call_pct).quantize(CENT),
        currency=fund.currency,
        agreement_signed=data.agreement_signed,
        makers=[actor.subject],
        state=State.DRAFT.value,
        undo_status="NONE",
        touched_by_hand=False,
        evaluation_attempts=0,
        created_at=now,
        updated_at=now,
        correlation_id=correlation_id.get() or uuid.uuid4().hex,
    )
    _set_deadline(row)
    session.add(row)
    session.flush()
    session.add(
        StateChange(
            transaction_id=row.id,
            from_state=None,
            to_state="DRAFT",
            trigger="create",
            actor=actor.subject,
            actor_name=actor.name,
            reason=None,
            at=now,
        )
    )
    audit.record(
        session,
        f"transaction:{row.id}",
        actor.subject,
        actor.role,
        "transaction.created",
        commitment=row.commitment,
        fund=row.fund_code,
        account=row.investor_account,
    )
    session.flush()
    return view(row)


def _owned(session: Session, transaction_id: uuid.UUID, actor: Principal) -> Subscription:
    row = _load(session, transaction_id, lock=True)
    if not actor.may_see_investor(row.investor_id):
        raise NotFound("No such transaction")
    return row


def sign_agreement(session: Session, transaction_id: uuid.UUID, actor: Principal) -> dict:
    row = _owned(session, transaction_id, actor)
    actor.require(Role.INVESTOR, Role.OPS_ANALYST)
    if row.state not in (State.DRAFT, State.ELIGIBILITY_REJECTED):
        raise Conflict("The agreement can no longer change")
    row.agreement_signed = True
    if actor.subject not in row.makers:
        row.makers = [*row.makers, actor.subject]
    audit.record(session, f"transaction:{row.id}", actor.subject, actor.role, "agreement.recorded")
    session.flush()
    return view(row)


def submit(session: Session, transaction_id: uuid.UUID, actor: Principal) -> dict:
    row = _owned(session, transaction_id, actor)
    if actor.subject not in row.makers:
        row.makers = [*row.makers, actor.subject]
    _apply(session, row, "submit", actor)
    row.submitted_at = clock.now()
    emit(session, "SubscriptionSubmitted", SubscriptionSubmitted(), aggregate_id=row.id, transaction_id=row.id)
    session.flush()
    return view(row)


def cancel(session: Session, transaction_id: uuid.UUID, actor: Principal, reason: str) -> dict:
    row = _owned(session, transaction_id, actor)
    actor.require(Role.INVESTOR, Role.OPS_ANALYST)
    if State(row.state) in IN_MOTION:
        row.cancel_requested_by = actor.subject
        audit.record(session, f"transaction:{row.id}", actor.subject, actor.role, "cancel.requested", reason=reason)
    else:
        _apply(session, row, "cancel", actor, reason)
        approval.withdraw(session, row.id)
        _undo(session, row)
    session.flush()
    return view(row)


def instruct(session: Session, transaction_id: uuid.UUID, actor: Principal) -> dict:
    row = _load(session, transaction_id, lock=True)
    if actor.subject in row.makers:
        raise Forbidden("You prepared this transaction", code="segregation_of_duties")
    _apply(session, row, "instruct", actor)
    _send_instruction(session, row, actor.subject)
    return view(row)


def retry(session: Session, transaction_id: uuid.UUID, actor: Principal, reason: str) -> dict:
    row = _load(session, transaction_id, lock=True)
    step = _apply(session, row, "retry", actor, reason)
    if step.target is State.ELIGIBILITY_PENDING:
        _start_checks(session, row)
    elif step.target is State.FUNDING_PENDING:
        _request_funds(session, row)
    elif step.target is State.SETTLEMENT_PENDING:
        sent = settlement.get(session, row.id)
        _send_instruction(session, row, sent["instructed_by"] if sent else actor.subject)
    return view(row)


def re_evaluate(session: Session, transaction_id: uuid.UUID, actor: Principal, reason: str) -> dict:
    row = _load(session, transaction_id, lock=True)
    _apply(session, row, "re_evaluate", actor, reason)
    _start_checks(session, row)
    return view(row)


def close(session: Session, transaction_id: uuid.UUID, actor: Principal, reason: str) -> dict:
    row = _load(session, transaction_id, lock=True)
    _apply(session, row, "close", actor, reason)
    return view(row)


def abandon(session: Session, transaction_id: uuid.UUID, actor: Principal, reason: str) -> dict:
    row = _load(session, transaction_id, lock=True)
    _apply(session, row, "abandon", actor, reason)
    _undo(session, row)
    return view(row)


def accept_partial(session: Session, transaction_id: uuid.UUID, actor: Principal) -> dict:
    """The settlement officer proposes and an operations manager confirms."""
    row = _load(session, transaction_id, lock=True)
    reply = settlement.get(session, row.id)
    if row.state != State.EXCEPTION or not reply or reply["status"] != "PARTIAL":
        raise Conflict("There is no partial settlement to accept")
    if not row.partial_proposed_by:
        actor.require(Role.SETTLEMENT)
        row.partial_proposed_by = actor.subject
        audit.record(
            session,
            f"transaction:{row.id}",
            actor.subject,
            actor.role,
            "partial.proposed",
            amount=reply["confirmed_amount"],
        )
    else:
        actor.require(Role.OPS_MANAGER)
        if actor.subject == row.partial_proposed_by:
            raise Forbidden("A different person must confirm", code="segregation_of_duties")
        audit.record(
            session,
            f"transaction:{row.id}",
            actor.subject,
            actor.role,
            "partial.accepted",
            amount=reply["confirmed_amount"],
        )
        _settle(session, row, reply["confirmed_amount"], None)
    session.flush()
    return view(row)


# What the workflow does


def _start_checks(session: Session, row: Subscription, cause: Envelope | None = None) -> None:
    row.evaluation_attempts += 1
    emit(
        session,
        "EvaluateEligibility",
        EvaluateEligibility(attempt=row.evaluation_attempts),
        aggregate_id=row.id,
        transaction_id=row.id,
        cause=cause,
    )


def _request_funds(session: Session, row: Subscription, cause: Envelope | None = None) -> None:
    emit(
        session,
        "ReserveFunds",
        ReserveFunds(investor_account=row.investor_account, amount=row.amount_due),
        aggregate_id=row.id,
        transaction_id=row.id,
        cause=cause,
    )


def _send_instruction(session: Session, row: Subscription, by: str) -> None:
    emit(
        session,
        "SendSettlementInstruction",
        SendSettlementInstruction(
            amount=row.amount_due,
            commitment=row.commitment,
            fund_code=row.fund_code,
            investor_account=row.investor_account,
            instructed_by=by,
        ),
        aggregate_id=row.id,
        transaction_id=row.id,
    )


def _settle(session: Session, row: Subscription, amount: Decimal, cause: Envelope | None) -> None:
    row.settled_amount = amount
    row.settled_commitment = (row.commitment * amount / row.amount_due).quantize(CENT)
    left = row.amount_due - amount
    journals = [
        JournalSpec(
            purpose="SETTLE_CASH",
            description="Pay sponsor (simulated)",
            lines=[
                Line(account=chart.payable(row.fund_code), side="D", amount=amount),
                Line(account=chart.BANK, side="C", amount=amount),
            ],
        ),
        JournalSpec(
            purpose="RECORD_INTEREST",
            description="Record fund interest at cost",
            lines=[
                Line(account=chart.interests_held(row.fund_code), side="D", amount=amount),
                Line(account=chart.interests_owed(row.investor_account), side="C", amount=amount),
            ],
        ),
    ]
    if left > 0:
        journals.append(
            JournalSpec(
                purpose="RETURN_REMAINDER",
                description="Return cash the sponsor did not accept",
                lines=[
                    Line(account=chart.payable(row.fund_code), side="D", amount=left),
                    Line(account=chart.available(row.investor_account), side="C", amount=left),
                ],
            )
        )
    emit(
        session,
        "PostJournals",
        PostJournals(reference=str(row.id), journals=journals, effective_date=clock.today()),
        aggregate_id=row.id,
        transaction_id=row.id,
        cause=cause,
    )


def _undo(session: Session, row: Subscription, cause: Envelope | None = None) -> None:
    """Reverse whatever was posted, newest first."""
    if row.undo_status != "NONE":
        return
    journals = [
        JournalSpec(purpose=f"REVERSE_{p}", description=f"Undo {p.lower()} journal", reverses_purpose=p)
        for p in ("INSTRUCT", "RESERVE")
        if ledger.amount_posted(session, str(row.id), p)
    ]
    if journals:
        row.undo_status = "PENDING"
        emit(
            session,
            "PostJournals",
            PostJournals(reference=str(row.id), journals=journals, effective_date=clock.today()),
            aggregate_id=row.id,
            transaction_id=row.id,
            cause=cause,
        )


def _exception(session: Session, row: Subscription, reason: str, category: str) -> None:
    if find(State(row.state), "raise_exception"):
        _apply(session, row, "raise_exception", SYSTEM, reason)
        alert(session, row.id, category, f"{row.reference}: {reason}", "high")


def _locked(session: Session, event: Envelope) -> Subscription:
    return _load(session, event.transaction_id, lock=True)


@consumer.on("SubscriptionSubmitted")
def on_submitted(session: Session, event: Envelope) -> None:
    row = _locked(session, event)
    if row.state == State.SUBMITTED:
        _apply(session, row, "start_checks")
        _start_checks(session, row, event)


@consumer.on("EligibilityValidated")
def on_eligible(session: Session, event: Envelope) -> None:
    row = _locked(session, event)
    if row.state == State.ELIGIBILITY_PENDING:
        _apply(session, row, "eligibility_passed")
        _apply(session, row, "request_funds")
        _request_funds(session, row, event)


@consumer.on("EligibilityRejected")
def on_ineligible(session: Session, event: Envelope) -> None:
    row = _locked(session, event)
    if row.state == State.ELIGIBILITY_PENDING:
        failed = event.typed().failed_rules
        _apply(session, row, "eligibility_failed", SYSTEM, "Failed: " + "; ".join(failed))


@consumer.on("FundingReserved")
def on_reserved(session: Session, event: Envelope) -> None:
    row = _locked(session, event)
    if row.state in TERMINAL:  # the reservation finished after the transaction was abandoned
        _undo(session, row, event)
        return
    if row.state != State.FUNDING_PENDING:
        return
    _apply(session, row, "funds_reserved")
    _apply(session, row, "route_approval")
    if row.cancel_requested_by:
        _apply(session, row, "cancel", SYSTEM, f"Cancel requested by {row.cancel_requested_by}")
        _undo(session, row, event)
        return
    emit(
        session,
        "RequestApproval",
        RequestApproval(amount=row.commitment, makers=row.makers),
        aggregate_id=row.id,
        cause=event,
    )


@consumer.on("FundingFailed")
def on_not_funded(session: Session, event: Envelope) -> None:
    payload: FundingOutcome = event.typed()
    row = _locked(session, event)
    if row.state == State.FUNDING_PENDING:
        _exception(session, row, f"Funding failed. {payload.reason}", "funding")


@consumer.on("TransactionApproved")
def on_approved(session: Session, event: Envelope) -> None:
    row = _locked(session, event)
    if row.state == State.APPROVAL_PENDING and approval.is_fully_approved(session, row.id):
        _apply(session, row, "approve")


@consumer.on("TransactionRejected")
def on_rejected(session: Session, event: Envelope) -> None:
    row = _locked(session, event)
    if row.state == State.APPROVAL_PENDING:
        _apply(session, row, "reject", SYSTEM, f"Rejected by an approver: {event.typed().reason}")
        _undo(session, row, event)


@consumer.on("SettlementConfirmed")
def on_confirmed(session: Session, event: Envelope) -> None:
    payload: SettlementConfirmed = event.typed()
    row = _locked(session, event)
    if row.state != State.SETTLEMENT_PENDING:
        audit.record(
            session,
            f"transaction:{row.id}",
            "system",
            "system",
            "event.ignored",
            event_type=event.event_type,
            event_id=event.event_id,
            state=row.state,
        )
        return
    if payload.confirmed == row.amount_due:
        _settle(session, row, payload.confirmed, event)
    else:
        _exception(
            session,
            row,
            f"Sponsor accepted ${payload.confirmed:,.2f} of ${row.amount_due:,.2f}.",
            "partial_settlement",
        )


@consumer.on("SettlementFailed")
def on_sponsor_rejected(session: Session, event: Envelope) -> None:
    payload: SettlementFailed = event.typed()
    row = _locked(session, event)
    if row.state == State.SETTLEMENT_PENDING:
        _apply(session, row, "sponsor_rejected", SYSTEM, f"Sponsor rejected: {payload.reason}")
        alert(session, row.id, "settlement", f"{row.reference}: Sponsor rejected it. {payload.reason}", "high")
        _undo(session, row, event)


@consumer.on("LedgerPosted")
def on_posted(session: Session, event: Envelope) -> None:
    payload: LedgerPosted = event.typed()
    if event.transaction_id is None:
        return
    if "SETTLE_CASH" in payload.purposes:
        row = _locked(session, event)
        if row.state == State.SETTLEMENT_PENDING:
            _apply(session, row, "settled")
        elif row.state == State.EXCEPTION and row.origin_state == State.SETTLEMENT_PENDING:
            _apply(session, row, "partial_settled", SYSTEM, "Partial settlement accepted")
        else:
            return
        row.settled_at = clock.now()
        assert row.settled_amount is not None and row.settled_commitment is not None
        emit(
            session,
            "TransactionSettled",
            TransactionSettled(
                amount=row.settled_amount,
                commitment=row.settled_commitment,
                fund_code=row.fund_code,
                investor_id=row.investor_id,
                investor_account=row.investor_account,
                trade_date=clock.today(),
            ),
            aggregate_id=row.id,
            cause=event,
        )
    elif "REVERSE_RESERVE" in payload.purposes:
        row = _locked(session, event)
        row.undo_status = "COMPLETE"


@consumer.on("LedgerRejected")
def on_ledger_refused(session: Session, event: Envelope) -> None:
    payload: LedgerRejected = event.typed()
    if event.transaction_id is None or "RESERVE" in payload.purposes:
        return
    row = _locked(session, event)
    _exception(session, row, f"The ledger refused {', '.join(payload.purposes)}. {payload.detail}", "ledger")


@consumer.on("PositionUpdated")
def on_position(session: Session, event: Envelope) -> None:
    if event.transaction_id is None:
        return
    row = _locked(session, event)
    if row.state == State.SETTLED:
        _apply(session, row, "queue_reconciliation")


@consumer.on("TransactionReconciled")
def on_reconciled(session: Session, event: Envelope) -> None:
    row = _locked(session, event)
    if row.state == State.RECONCILIATION_PENDING:
        _apply(session, row, "matched")
    elif row.state == State.EXCEPTION and row.origin_state == State.RECONCILIATION_PENDING:
        _apply(session, row, "break_resolved", SYSTEM, "Break resolved and approved")


@consumer.on("ReconciliationExceptionRaised")
def on_break(session: Session, event: Envelope) -> None:
    payload: ReconciliationExceptionRaised = event.typed()
    if event.transaction_id is None:
        return
    row = _locked(session, event)
    if row.state == State.RECONCILIATION_PENDING:
        kind = payload.break_type.replace("_", " ").lower()
        _exception(session, row, f"Reconciliation found a break: {kind}.", "reconciliation")


@consumer.on("ProcessingFailed")
def on_processing_failed(session: Session, event: Envelope) -> None:
    payload: ProcessingFailed = event.typed()
    if event.transaction_id is None:
        return
    row = _locked(session, event)
    _exception(session, row, f"{payload.failed_type} could not be processed by {payload.consumer}.", "processing")


def run_deadlines(session: Session, limit: int = 50) -> int:
    """Called on a timer by the worker."""
    rows = list(
        session.scalars(
            select(Subscription)
            .where(Subscription.deadline_at <= clock.now())
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    )
    for row in rows:
        action, row.deadline_at, row.deadline_action = row.deadline_action, None, None
        if action == "escalate":
            alert(session, row.id, "approval", f"{row.reference}: approval is overdue.", "high")
        elif action == "raise_exception":
            _exception(session, row, "No answer within the time limit.", "timeout")
        elif action == "abandon":
            _apply(session, row, "abandon", SYSTEM, "The funding window ended")
            _undo(session, row)
        elif action:
            _apply(session, row, action, SYSTEM, "Expired")
    return len(rows)
