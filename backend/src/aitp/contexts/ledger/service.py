"""Published interface of the Financial Ledger. Journals are only ever added."""

import hashlib
import json
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from aitp.contexts.ledger import accounts as chart
from aitp.contexts.ledger.models import Account, AdjustmentRequest, Journal, JournalLine
from aitp.platform import audit, clock
from aitp.platform.errors import Conflict, DomainError, Forbidden, NotFound
from aitp.platform.events import Envelope, JournalSpec, LedgerPosted, LedgerRejected, Line, PostJournals, emit
from aitp.platform.messaging import Consumer
from aitp.platform.security import Principal, Role

consumer = Consumer("ledger", role="ledger")
ZERO = Decimal(0)


class Refused(Exception):
    def __init__(self, reason: str, detail: str):
        super().__init__(detail)
        self.reason, self.detail = reason, detail


def _hash(currency: str, lines: list[Line]) -> str:
    rows = sorted([x.account, x.side, f"{x.amount:.4f}"] for x in lines)
    return hashlib.sha256(json.dumps([currency, rows]).encode()).hexdigest()


def _existing(session: Session, reference: str, purpose: str) -> Journal | None:
    return session.scalar(select(Journal).where(Journal.reference == reference, Journal.purpose == purpose))


def _resolve(session: Session, reference: str, spec: JournalSpec) -> tuple[list[Line], Journal | None]:
    if not spec.reverses_purpose:
        return spec.lines, None
    original = _existing(session, reference, spec.reverses_purpose)
    if original is None:
        raise DomainError(f"There is no {spec.reverses_purpose} journal to reverse for {reference}")
    flipped = [
        Line(account=x.account_code, side="C" if x.side == "D" else "D", amount=x.amount) for x in original.lines
    ]
    return flipped, original


def post(session: Session, command: PostJournals, event_id: uuid.UUID, correlation: str) -> tuple[list[Journal], bool]:
    """Post every journal in the command, or none.

    Returns the journals and whether they were already there. The unique key on reference and purpose
    stops a second posting even if the same request arrives under a new event ID.
    """
    known = [_existing(session, command.reference, j.purpose) for j in command.journals]
    resolved = [(spec, *_resolve(session, command.reference, spec)) for spec in command.journals]
    if any(known):
        for journal, (_, lines, _original) in zip(known, resolved, strict=True):
            if journal is None or journal.content_hash != _hash(command.currency, lines):
                raise Conflict("This reference was already posted with different content", code="ledger_key_reused")
        return [j for j in known if j], True

    change: dict[str, list[Decimal]] = defaultdict(lambda: [ZERO, ZERO])
    for spec, lines, _ in resolved:
        debit = sum((x.amount for x in lines if x.side == "D"), ZERO)
        credit = sum((x.amount for x in lines if x.side == "C"), ZERO)
        if not lines or debit != credit:
            raise DomainError(f"{spec.purpose} does not balance: debits {debit}, credits {credit}")
        for x in lines:
            change[x.account][0 if x.side == "D" else 1] += x.amount

    accounts = _lock(session, sorted(change), command.currency)
    for code, (debit, credit) in change.items():
        account = accounts[code]
        account.debits += debit
        account.credits += credit
        if account.floor_zero and account.balance < 0:
            short = -account.balance
            raise Refused(
                "INSUFFICIENT_FUNDS" if code.startswith("2100.") else "BALANCE_BELOW_ZERO",
                f"{account.name} is short by ${short:,.2f}.",
            )

    journals = []
    for spec, lines, original in resolved:
        journal = Journal(
            id=uuid.uuid4(),
            reference=command.reference,
            purpose=spec.purpose,
            description=spec.description,
            currency=command.currency,
            posting_date=clock.today(),
            effective_date=command.effective_date,
            posted_at=clock.now(),
            reverses_id=original.id if original else None,
            content_hash=_hash(command.currency, lines),
            event_id=event_id,
            correlation_id=correlation,
            lines=[
                JournalLine(line_no=n, account_code=x.account, side=x.side, amount=x.amount)
                for n, x in enumerate(lines, start=1)
            ],
        )
        session.add(journal)
        journals.append(journal)
    session.flush()
    return journals, False


def _lock(session: Session, codes: list[str], currency: str) -> dict[str, Account]:
    """Open missing accounts, then lock in code order so two postings cannot deadlock."""
    for code in codes:
        kind, owner = chart.describe(code)
        session.execute(
            insert(Account)
            .values(
                code=code,
                name=kind.name,
                category=kind.category,
                normal_side=kind.normal,
                floor_zero=kind.floor_zero,
                owner=owner,
                currency=currency,
                debits=ZERO,
                credits=ZERO,
                opened_at=clock.now(),
            )
            .on_conflict_do_nothing()
        )
    rows = session.scalars(
        select(Account)
        .where(Account.code.in_(codes))
        .order_by(Account.code)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    found = {a.code: a for a in rows}
    for account in found.values():
        if account.currency != currency:
            raise DomainError(f"Account {account.code} is kept in {account.currency}")
    return found


@consumer.on("PostJournals")
def handle_post(session: Session, event: Envelope) -> None:
    command: PostJournals = event.typed()
    purposes = [j.purpose for j in command.journals]
    try:
        with session.begin_nested():
            journals, already = post(session, command, event.event_id, event.correlation_id)
    except Refused as refusal:
        emit(
            session,
            "LedgerRejected",
            LedgerRejected(
                reference=command.reference, purposes=purposes, reason=refusal.reason, detail=refusal.detail
            ),
            aggregate_id=command.reference,
            cause=event,
        )
        return
    if not already:
        audit.record(
            session,
            f"ledger:{command.reference}",
            "ledger",
            "service",
            "journal.posted",
            journals=[{"number": j.number, "purpose": j.purpose} for j in journals],
        )
    emit(
        session,
        "LedgerPosted",
        LedgerPosted(
            reference=command.reference,
            purposes=purposes,
            journal_ids=[j.id for j in journals],
            already_posted=already,
        ),
        aggregate_id=command.reference,
        cause=event,
    )


# Queries


def view(journal: Journal, reversed_by: int | None = None, reverses: int | None = None) -> dict:
    return {
        "id": journal.id,
        "number": journal.number,
        "reference": journal.reference,
        "purpose": journal.purpose,
        "description": journal.description,
        "currency": journal.currency,
        "posting_date": journal.posting_date,
        "effective_date": journal.effective_date,
        "posted_at": journal.posted_at,
        "event_id": journal.event_id,
        "reverses": reverses,
        "reversed_by": reversed_by,
        "total": sum((x.amount for x in journal.lines if x.side == "D"), ZERO),
        "lines": [
            {
                "account": x.account_code,
                "account_name": chart.describe(x.account_code)[0].name,
                "side": x.side,
                "amount": x.amount,
            }
            for x in journal.lines
        ],
    }


def journals(
    session: Session,
    *,
    reference: str | None = None,
    account: str | None = None,
    purpose: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict]:
    query = select(Journal).order_by(Journal.number.desc()).limit(min(limit, 500)).offset(offset)
    if reference:
        query = query.where(Journal.reference == reference)
    if purpose:
        query = query.where(Journal.purpose == purpose)
    if account:
        query = query.where(Journal.id.in_(select(JournalLine.journal_id).where(JournalLine.account_code == account)))
    rows = list(session.scalars(query))
    ids = [j.id for j in rows]
    undone = dict(
        session.execute(select(Journal.reverses_id, Journal.number).where(Journal.reverses_id.in_(ids))).all()
    )
    originals = dict(
        session.execute(
            select(Journal.id, Journal.number).where(Journal.id.in_([j.reverses_id for j in rows if j.reverses_id]))
        ).all()
    )
    return [view(j, undone.get(j.id), originals.get(j.reverses_id) if j.reverses_id else None) for j in rows]


def journal_count(session: Session, reference: str) -> int:
    return session.scalar(select(func.count()).select_from(Journal).where(Journal.reference == reference)) or 0


def amount_posted(session: Session, reference: str, purpose: str) -> Decimal | None:
    journal = _existing(session, reference, purpose)
    if journal is None:
        return None
    undone = session.scalar(select(Journal.id).where(Journal.reverses_id == journal.id))
    return ZERO if undone else sum((x.amount for x in journal.lines if x.side == "D"), ZERO)


def available_cash(session: Session, investor_account: str) -> Decimal:
    account = session.get(Account, chart.available(investor_account))
    return account.balance if account else ZERO


def cash(session: Session, investor_account: str) -> dict:
    held = session.get(Account, chart.reserved(investor_account))
    return {"available": available_cash(session, investor_account), "reserved": held.balance if held else ZERO}


def interests_at_cost(session: Session, investor_account: str) -> Decimal:
    account = session.get(Account, chart.interests_owed(investor_account))
    return account.balance if account else ZERO


def trial_balance(session: Session) -> dict:
    rows: list[dict[str, Any]] = [
        {
            "code": a.code,
            "name": a.name,
            "category": a.category,
            "owner": a.owner,
            "debit": a.balance if a.normal_side == "D" else ZERO,
            "credit": a.balance if a.normal_side == "C" else ZERO,
        }
        for a in session.scalars(select(Account).order_by(Account.code))
    ]
    debit, credit = sum((r["debit"] for r in rows), ZERO), sum((r["credit"] for r in rows), ZERO)
    return {"as_of": clock.now(), "rows": rows, "debits": debit, "credits": credit, "balanced": debit == credit}


def stored_balances_match_journals(session: Session) -> bool:
    """Prove the running balances by adding up every journal line again."""
    totals = {
        (code, side): total
        for code, side, total in session.execute(
            select(JournalLine.account_code, JournalLine.side, func.sum(JournalLine.amount)).group_by(
                JournalLine.account_code, JournalLine.side
            )
        )
    }
    return all(
        a.debits == totals.get((a.code, "D"), ZERO) and a.credits == totals.get((a.code, "C"), ZERO)
        for a in session.scalars(select(Account))
    )


# Manual entries, always with two people


def request_adjustment(
    session: Session,
    actor: Principal,
    *,
    reason: str,
    journal_id: uuid.UUID | None = None,
    lines: list[Line] | None = None,
) -> AdjustmentRequest:
    actor.require(Role.OPS_ANALYST, Role.OPS_MANAGER)
    request_id = uuid.uuid4()
    if journal_id:
        original = session.get(Journal, journal_id)
        if original is None:
            raise NotFound("No such journal")
        if original.reverses_id or session.scalar(select(Journal.id).where(Journal.reverses_id == original.id)):
            raise Conflict("This journal is a reversal or was already reversed")
        if original.purpose in ("RESERVE", "INSTRUCT", "SETTLE_CASH", "RECORD_INTEREST", "RETURN_REMAINDER"):
            raise DomainError("Workflow journals are reversed by the workflow, not by hand", code="workflow_journal")
        kind, reference = "REVERSAL", original.reference
        spec = JournalSpec(
            purpose=f"REVERSE_{original.purpose}"[:60], description=reason, reverses_purpose=original.purpose
        )
    else:
        checked = lines or []
        if len(checked) < 2:
            raise DomainError("An adjustment needs at least two lines")
        debit = sum((x.amount for x in checked if x.side == "D"), ZERO)
        if debit != sum((x.amount for x in checked if x.side == "C"), ZERO):
            raise DomainError("Debits and credits must be equal", code="unbalanced")
        for x in checked:
            if session.get(Account, x.account) is None:
                raise NotFound(f"No such account: {x.account}")
        kind, reference = "ADJUSTMENT", f"adj-{request_id}"
        spec = JournalSpec(purpose="ADJUSTMENT", description=reason, lines=checked)
    row = AdjustmentRequest(
        id=request_id,
        kind=kind,
        reference=reference,
        reason=reason,
        spec=spec.model_dump(mode="json"),
        status="REQUESTED",
        requested_by=actor.subject,
        requested_at=clock.now(),
    )
    session.add(row)
    audit.record(
        session, f"adjustment:{row.id}", actor.subject, actor.role, "adjustment.requested", kind=kind, reason=reason
    )
    return row


def decide_adjustment(session: Session, actor: Principal, request_id: uuid.UUID, approve: bool) -> AdjustmentRequest:
    actor.require(Role.CONTROLLER)
    actor.require_recent_code()
    row = session.get(AdjustmentRequest, request_id, with_for_update=True)
    if row is None:
        raise NotFound("No such request")
    if row.status != "REQUESTED":
        raise Conflict("This request was already decided")
    if row.requested_by == actor.subject:
        raise Forbidden("You cannot approve your own request", code="segregation_of_duties")
    row.status, row.decided_by, row.decided_at = "APPROVED" if approve else "REJECTED", actor.subject, clock.now()
    audit.record(session, f"adjustment:{row.id}", actor.subject, actor.role, f"adjustment.{row.status.lower()}")
    if approve:
        emit(
            session,
            "PostJournals",
            PostJournals(
                reference=row.reference, journals=[JournalSpec.model_validate(row.spec)], effective_date=clock.today()
            ),
            aggregate_id=row.id,
        )
    return row


def adjustments(session: Session) -> list[dict]:
    rows = session.scalars(select(AdjustmentRequest).order_by(AdjustmentRequest.requested_at.desc()).limit(100))
    return [
        {
            k: getattr(r, k)
            for k in (
                "id",
                "kind",
                "reference",
                "reason",
                "status",
                "requested_by",
                "requested_at",
                "decided_by",
                "decided_at",
            )
        }
        for r in rows
    ]


def deposit(session: Session, investor_account: str, amount: Decimal, reference: str, on: date) -> None:
    """Simulated incoming cash. No bank is contacted."""
    emit(
        session,
        "PostJournals",
        PostJournals(
            reference=reference,
            effective_date=on,
            journals=[
                JournalSpec(
                    purpose="DEPOSIT",
                    description="Simulated cash deposit",
                    lines=[
                        Line(account=chart.BANK, side="D", amount=amount),
                        Line(account=chart.available(investor_account), side="C", amount=amount),
                    ],
                )
            ],
        ),
        aggregate_id=reference,
    )
