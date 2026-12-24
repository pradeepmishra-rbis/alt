"""Published interface of Position Management. Committed, funded and current value stay separate."""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from aitp.contexts.ledger import accounts as chart
from aitp.contexts.position.models import Activity, Position
from aitp.contexts.product import service as product
from aitp.platform import audit, clock
from aitp.platform.errors import DomainError, NotFound
from aitp.platform.events import (
    Envelope,
    JournalSpec,
    LedgerPosted,
    LedgerRejected,
    Line,
    PositionUpdated,
    PostJournals,
    TransactionSettled,
    emit,
)
from aitp.platform.messaging import Consumer
from aitp.platform.models import Alert
from aitp.platform.security import Principal, Role

consumer = Consumer("position")
ZERO, UNIT = Decimal(0), Decimal("0.000001")


def _open(session: Session, investor_id: uuid.UUID, account: str, fund_code: str) -> Position:
    row = session.scalar(
        select(Position).where(Position.investor_account == account, Position.fund_code == fund_code).with_for_update()
    )
    if row is None:
        row = Position(
            id=uuid.uuid4(),
            investor_id=investor_id,
            investor_account=account,
            fund_code=fund_code,
            committed=ZERO,
            called=ZERO,
            funded=ZERO,
            distributed=ZERO,
            units=ZERO,
            updated_at=clock.now(),
        )
        session.add(row)
        session.flush()
    return row


@consumer.on("TransactionSettled")
def on_settled(session: Session, event: Envelope) -> None:
    p: TransactionSettled = event.typed()
    reference = str(event.transaction_id)
    if session.scalar(select(Activity).where(Activity.reference == reference)):
        return
    row = _open(session, p.investor_id, p.investor_account, p.fund_code)
    nav = product.get(session, p.fund_code).nav_per_unit
    units = (p.amount / nav).quantize(UNIT)
    session.add(
        Activity(
            position_id=row.id,
            reference=reference,
            kind="SUBSCRIPTION",
            status="POSTED",
            amount=p.amount,
            commitment_change=p.commitment,
            units_change=units,
            nav_per_unit=nav,
            trade_date=p.trade_date,
            requested_by="system",
            created_at=clock.now(),
        )
    )
    row.committed += p.commitment
    row.called += p.amount
    row.funded += p.amount
    row.units += units
    row.updated_at = clock.now()
    emit(
        session,
        "PositionUpdated",
        PositionUpdated(position_id=row.id, kind="SUBSCRIPTION"),
        aggregate_id=row.id,
        cause=event,
    )


def request_activity(session: Session, actor: Principal, position_id: uuid.UUID, kind: str, amount: Decimal) -> dict:
    """Start a capital call or a distribution. The position changes only after the ledger posts."""
    actor.require(Role.SETTLEMENT if kind == "CAPITAL_CALL" else Role.CONTROLLER)
    actor.require_recent_code()
    row = session.get(Position, position_id, with_for_update=True)
    if row is None:
        raise NotFound("No such position")
    if kind == "CAPITAL_CALL" and amount > row.committed - row.called:
        raise DomainError("The call is larger than the unfunded commitment", code="over_commitment")
    nav = product.get(session, row.fund_code).nav_per_unit
    activity = Activity(
        id=uuid.uuid4(),
        position_id=row.id,
        reference=f"act-{uuid.uuid4()}",
        kind=kind,
        status="REQUESTED",
        amount=amount,
        commitment_change=ZERO,
        nav_per_unit=nav,
        trade_date=clock.today(),
        units_change=(amount / nav).quantize(UNIT) if kind == "CAPITAL_CALL" else ZERO,
        requested_by=actor.subject,
        created_at=clock.now(),
    )
    session.add(activity)
    cash = chart.available(row.investor_account)
    if kind == "CAPITAL_CALL":
        journals = [
            JournalSpec(
                purpose="CALL_CASH",
                description="Pay capital call (simulated)",
                lines=[Line(account=cash, side="D", amount=amount), Line(account=chart.BANK, side="C", amount=amount)],
            ),
            JournalSpec(
                purpose="CALL_INTEREST",
                description="Record called interest at cost",
                lines=[
                    Line(account=chart.interests_held(row.fund_code), side="D", amount=amount),
                    Line(account=chart.interests_owed(row.investor_account), side="C", amount=amount),
                ],
            ),
        ]
    else:
        journals = [
            JournalSpec(
                purpose="DISTRIBUTION",
                description="Receive distribution (simulated)",
                lines=[Line(account=chart.BANK, side="D", amount=amount), Line(account=cash, side="C", amount=amount)],
            )
        ]
    emit(
        session,
        "PostJournals",
        PostJournals(reference=activity.reference, journals=journals, effective_date=clock.today()),
        aggregate_id=activity.id,
    )
    audit.record(session, f"position:{row.id}", actor.subject, actor.role, f"position.{kind.lower()}", amount=amount)
    session.flush()
    return {"id": activity.id, "status": activity.status, "reference": activity.reference}


def _requested(session: Session, reference: str) -> Activity | None:
    return session.scalar(
        select(Activity).where(Activity.reference == reference, Activity.status == "REQUESTED").with_for_update()
    )


@consumer.on("LedgerPosted")
def on_posted(session: Session, event: Envelope) -> None:
    payload: LedgerPosted = event.typed()
    activity = _requested(session, payload.reference)
    if activity is None:
        return
    row = session.get_one(Position, activity.position_id, with_for_update=True)
    if activity.kind == "CAPITAL_CALL":
        row.called += activity.amount
        row.funded += activity.amount
        row.units += activity.units_change
    else:
        row.distributed += activity.amount
    activity.status, row.updated_at = "POSTED", clock.now()
    emit(
        session,
        "PositionUpdated",
        PositionUpdated(position_id=row.id, kind=activity.kind),
        aggregate_id=row.id,
        cause=event,
    )


@consumer.on("LedgerRejected")
def on_refused(session: Session, event: Envelope) -> None:
    payload: LedgerRejected = event.typed()
    activity = _requested(session, payload.reference)
    if activity:
        activity.status = "REFUSED"
        session.add(
            Alert(
                severity="high",
                category="position",
                raised_at=clock.now(),
                message=f"{activity.kind.replace('_', ' ').title()} refused: {payload.detail}",
            )
        )


def view(session: Session, row: Position) -> dict:
    fund = product.get(session, row.fund_code)
    history = session.scalars(select(Activity).where(Activity.position_id == row.id).order_by(Activity.created_at))
    return {
        "id": row.id,
        "investor_id": row.investor_id,
        "investor_account": row.investor_account,
        "fund_code": row.fund_code,
        "fund_name": fund.name,
        "asset_class": fund.asset_class,
        "committed": row.committed,
        "called": row.called,
        "funded": row.funded,
        "unfunded": row.committed - row.called,
        "distributed": row.distributed,
        "units": row.units,
        "ownership": (row.units / fund.units_outstanding).quantize(Decimal("0.00000001")),
        "nav_per_unit": fund.nav_per_unit,
        "nav_date": fund.nav_date,
        "current_value": (row.units * fund.nav_per_unit).quantize(Decimal("0.01")),
        "updated_at": row.updated_at,
        "activity": [
            {
                k: getattr(a, k)
                for k in ("reference", "kind", "status", "amount", "units_change", "nav_per_unit", "trade_date")
            }
            for a in history
        ],
    }


def list_all(session: Session, investor_id: uuid.UUID | None = None) -> list[dict]:
    query = select(Position).order_by(Position.investor_account, Position.fund_code)
    if investor_id:
        query = query.where(Position.investor_id == investor_id)
    return [view(session, r) for r in session.scalars(query)]


def subscription_amount(session: Session, transaction_id: uuid.UUID) -> Decimal | None:
    return session.scalar(select(Activity.amount).where(Activity.reference == str(transaction_id)))


def funded_by_account(session: Session) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = {}
    for account, funded in session.execute(select(Position.investor_account, Position.funded)):
        totals[account] = totals.get(account, ZERO) + funded
    return totals
