"""Published interface of Reconciliation. It reads five record sets and edits none of them."""

import uuid
from collections import defaultdict
from contextlib import suppress
from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from aitp.config import get_settings
from aitp.contexts.ledger import service as ledger
from aitp.contexts.position import service as position
from aitp.contexts.reconciliation.matching import Internal, compare
from aitp.contexts.reconciliation.models import Break, ExternalFile, ExternalRecord, Match, Run
from aitp.contexts.transaction import service as transaction
from aitp.contexts.transaction.state_machine import TERMINAL, State
from aitp.platform import audit, clock
from aitp.platform.errors import Conflict, DomainError, Forbidden, NotFound
from aitp.platform.events import (
    ReconciliationCompleted,
    ReconciliationExceptionRaised,
    TransactionReconciled,
    emit,
)
from aitp.platform.models import Alert
from aitp.platform.security import SYSTEM, Principal, Role

ACTIONS = {
    "SPONSOR_CORRECTION": "The outside record was wrong; record the corrected amount",
    "ACCEPT_DIFFERENCE": "Accept the difference and document why",
    "DISCARD_EXTERNAL": "Discard the outside record that does not belong",
}
ZERO = Decimal(0)


class StatementRecord(BaseModel):
    """Canonical statement line. Every inbound channel maps to this first."""

    source: str = Field(pattern="^(SPONSOR|BANK)$")
    external_id: str = Field(min_length=1, max_length=80)
    transaction_ref: str = Field(min_length=1, max_length=64)
    fund_code: str = Field(min_length=1, max_length=20)
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    value_date: date


def ingest(session: Session, records: list[StatementRecord], channel: str, file_id: uuid.UUID | None = None) -> int:
    """Store statement lines. A line already seen is ignored."""
    added = 0
    for r in records:
        stored = session.scalar(
            insert(ExternalRecord)
            .values(
                id=uuid.uuid4(),
                **r.model_dump(),
                status="ACTIVE",
                channel=channel,
                file_id=file_id,
                received_at=clock.now(),
            )
            .on_conflict_do_nothing(index_elements=["source", "external_id"])
            .returning(ExternalRecord.id)
        )
        added += stored is not None
    return added


def _external(session: Session) -> dict[str, dict[str, list[ExternalRecord]]]:
    grouped: dict[str, dict[str, list[ExternalRecord]]] = defaultdict(lambda: {"SPONSOR": [], "BANK": []})
    for r in session.scalars(select(ExternalRecord).where(ExternalRecord.status == "ACTIVE")):
        grouped[r.transaction_ref][r.source].append(r)
    return grouped


def _look(session: Session, row: dict, external: dict, tolerance: Decimal):
    theirs = external.get(str(row["id"]), {"SPONSOR": [], "BANK": []})
    ours = Internal(
        transaction=row["settled_amount"],
        ledger=ledger.amount_posted(session, str(row["id"]), "SETTLE_CASH"),
        position=position.subscription_amount(session, row["id"]),
    )
    late = row["settled_at"] < clock.now() - timedelta(hours=get_settings().statement_grace_hours)
    verdict = compare(ours, [r.amount for r in theirs["SPONSOR"]], [r.amount for r in theirs["BANK"]], tolerance, late)
    sources = {
        "transaction": str(ours.transaction),
        "ledger": str(ours.ledger) if ours.ledger is not None else None,
        "position": str(ours.position) if ours.position is not None else None,
        "bank": [{"id": r.external_id, "amount": str(r.amount), "date": str(r.value_date)} for r in theirs["BANK"]],
        "sponsor": [
            {"id": r.external_id, "amount": str(r.amount), "date": str(r.value_date)} for r in theirs["SPONSOR"]
        ],
    }
    return verdict, sources


def preview(session: Session) -> dict:
    """Match without saving anything. This is what the assistant may use."""
    external, tolerance = _external(session), get_settings().reconciliation_tolerance
    rows = []
    for row in transaction.in_state(session, State.RECONCILIATION_PENDING):
        verdict, sources = _look(session, row, external, tolerance)
        rows.append(
            {
                "reference": row["reference"],
                "outcome": verdict.outcome,
                "sources": sources,
                "breaks": [b[0] for b in verdict.breaks],
            }
        )
    return {"saved": False, "checked": len(rows), "results": rows}


def run(session: Session, actor: Principal = SYSTEM) -> dict:
    if actor is not SYSTEM:
        actor.require(Role.OPS_ANALYST, Role.OPS_MANAGER, Role.CONTROLLER)
    session.execute(text("SELECT pg_advisory_xact_lock(7001)"))  # one run at a time
    started, tolerance, external = clock.now(), get_settings().reconciliation_tolerance, _external(session)
    run_id = uuid.uuid4()
    counts = {"matched": 0, "in_transit": 0, "breaks": 0}
    pending = transaction.in_state(session, State.RECONCILIATION_PENDING)
    last_file = session.scalar(select(func.max(ExternalRecord.received_at)))
    record = Run(
        id=run_id,
        started_by=actor.subject,
        started_at=started,
        finished_at=started,
        tolerance=tolerance,
        cut_offs={"internal": started.isoformat(), "external": last_file.isoformat() if last_file else None},
        checked=len(pending),
        matched=0,
        in_transit=0,
        breaks=0,
    )
    session.add(record)
    session.flush()

    for row in pending:
        verdict, sources = _look(session, row, external, tolerance)
        session.add(Match(run_id=run_id, transaction_id=row["id"], outcome=verdict.outcome, sources=sources))
        if verdict.outcome == "IN_TRANSIT":
            counts["in_transit"] += 1
        elif verdict.outcome == "BREAK":
            for kind, expected, actual, detail in verdict.breaks:
                counts["breaks"] += _open(
                    session, run_id, row["id"], f"{row['id']}:{kind}:{detail}", kind, expected, actual, detail, sources
                )
        else:
            counts["matched"] += 1
            emit(
                session,
                "TransactionReconciled",
                TransactionReconciled(run_id=run_id),
                aggregate_id=run_id,
                transaction_id=row["id"],
            )

    counts["breaks"] += _unknown_external(session, run_id, external)
    counts["breaks"] += _position_totals(session, run_id)
    record.finished_at = clock.now()
    record.matched, record.in_transit, record.breaks = counts["matched"], counts["in_transit"], counts["breaks"]
    emit(
        session,
        "ReconciliationCompleted",
        ReconciliationCompleted(run_id=run_id, matched=counts["matched"], breaks=counts["breaks"]),
        aggregate_id=run_id,
    )
    if len(pending) or counts["breaks"]:
        audit.record(
            session,
            f"reconciliation:{run_id}",
            actor.subject,
            actor.role or "system",
            "reconciliation.run",
            checked=len(pending),
            **counts,
        )
    session.flush()
    return {"id": run_id, "checked": len(pending), **counts}


def _unknown_external(session: Session, run_id: uuid.UUID, external: dict) -> int:
    """Outside records that point to nothing we settled."""
    opened = 0
    for ref, sides in external.items():
        known = None
        with suppress(ValueError, NotFound):
            known = transaction.get(session, uuid.UUID(ref))
        if known and (known["settled_amount"] is not None or known["state"] not in TERMINAL):
            continue  # settled ones are matched above; ones still in progress may simply be ahead of us
        for r in [*sides["SPONSOR"], *sides["BANK"]]:
            opened += _open(
                session,
                run_id,
                None,
                f"external:{r.source}:{r.external_id}",
                "UNMATCHED_EXTERNAL",
                None,
                r.amount,
                f"{r.source.title()} record {r.external_id} matches no settled transaction.",
                {r.source.lower(): [{"id": r.external_id, "amount": str(r.amount), "date": str(r.value_date)}]},
            )
    return opened


def _position_totals(session: Session, run_id: uuid.UUID) -> int:
    opened = 0
    for account, funded in position.funded_by_account(session).items():
        at_cost = ledger.interests_at_cost(session, account)
        if at_cost != funded:
            opened += _open(
                session,
                run_id,
                None,
                f"position:{account}:{funded}:{at_cost}",
                "POSITION_MISMATCH",
                at_cost,
                funded,
                f"Funded positions of {account} differ from interests at cost in the ledger.",
                {"ledger": str(at_cost), "position": str(funded)},
            )
    return opened


def _open(session, run_id, transaction_id, fingerprint, kind, expected, actual, detail, sources) -> int:
    known = session.scalar(select(Break).where(Break.fingerprint == fingerprint, Break.status != "RESOLVED"))
    if known:
        return 0
    row = Break(
        id=uuid.uuid4(),
        number=f"BRK-{session.scalar(text("SELECT nextval('recon.break_seq')"))}",
        run_id=run_id,
        transaction_id=transaction_id,
        fingerprint=fingerprint,
        type=kind,
        expected=expected,
        actual=actual,
        detail=detail,
        sources=sources,
        status="OPEN",
        opened_at=clock.now(),
    )
    session.add(row)
    session.flush()
    if transaction_id:
        emit(
            session,
            "ReconciliationExceptionRaised",
            ReconciliationExceptionRaised(break_id=row.id, break_type=kind),
            aggregate_id=row.id,
            transaction_id=transaction_id,
        )
    else:
        session.add(
            Alert(
                severity="medium", category="reconciliation", message=f"{row.number}: {detail}", raised_at=clock.now()
            )
        )
    return 1


def _get(session: Session, break_id: uuid.UUID) -> Break:
    row = session.get(Break, break_id, with_for_update=True)
    if row is None:
        raise NotFound("No such break")
    return row


def propose(
    session: Session,
    actor: Principal,
    break_id: uuid.UUID,
    action: str,
    note: str,
    assistant_run_id: uuid.UUID | None = None,
) -> dict:
    actor.require(Role.OPS_ANALYST, Role.OPS_MANAGER)
    row = _get(session, break_id)
    if row.status != "OPEN":
        raise Conflict("This break already has a proposal")
    if action not in ACTIONS:
        raise DomainError("Unknown resolution")
    if action in ("SPONSOR_CORRECTION", "ACCEPT_DIFFERENCE") and row.type != "AMOUNT_MISMATCH":
        raise DomainError("That resolution fits only amount differences", code="wrong_resolution")
    if action == "DISCARD_EXTERNAL" and row.type not in ("DUPLICATE_EXTERNAL", "UNMATCHED_EXTERNAL"):
        raise DomainError("That resolution fits only surplus outside records", code="wrong_resolution")
    if len(note.strip()) < 5:
        raise DomainError("Explain the resolution", code="note_required")
    row.status, row.action, row.note = "PROPOSED", action, note
    row.assistant_run_id, row.proposed_by, row.proposed_at = assistant_run_id, actor.subject, clock.now()
    audit.record(
        session,
        f"break:{row.id}",
        actor.subject,
        actor.role,
        "break.proposed",
        action=action,
        note=note,
        assistant_run_id=assistant_run_id,
    )
    session.flush()
    return view(session, row)


def decide(session: Session, actor: Principal, break_id: uuid.UUID, approve: bool) -> dict:
    actor.require(Role.CONTROLLER)
    row = _get(session, break_id)
    if row.status != "PROPOSED":
        raise Conflict("There is no proposal to decide")
    if actor.subject == row.proposed_by:
        raise Forbidden("A different person must approve the resolution", code="segregation_of_duties")
    actor.require_recent_code()
    row.decided_by, row.decided_at = actor.subject, clock.now()
    audit.record(
        session,
        f"break:{row.id}",
        actor.subject,
        actor.role,
        "break.resolved" if approve else "break.returned",
        action=row.action,
    )
    if not approve:
        row.status = "OPEN"
        session.flush()
        return view(session, row)
    row.status = "RESOLVED"
    _carry_out(session, row)
    session.flush()
    if row.transaction_id:
        left = session.scalar(
            select(func.count())
            .select_from(Break)
            .where(Break.transaction_id == row.transaction_id, Break.status != "RESOLVED")
        )
        audit.record(
            session,
            f"transaction:{row.transaction_id}",
            actor.subject,
            actor.role,
            "break.resolved",
            number=row.number,
            action=row.action,
            note=row.note,
        )
        if not left:
            emit(
                session,
                "TransactionReconciled",
                TransactionReconciled(run_id=row.run_id),
                aggregate_id=row.id,
                transaction_id=row.transaction_id,
            )
    return view(session, row)


def _carry_out(session: Session, row: Break) -> None:
    """Outside records are marked, never rewritten, so the original line stays visible."""
    surplus = {(s.upper(), item["id"]) for s in ("sponsor", "bank") for item in row.sources.get(s) or []}
    records = [
        r
        for r in session.scalars(select(ExternalRecord).where(ExternalRecord.external_id.in_([i for _, i in surplus])))
        if (r.source, r.external_id) in surplus and r.status == "ACTIVE"
    ]
    if row.action == "SPONSOR_CORRECTION":
        for r in records:
            if row.expected is not None and r.amount != row.expected:
                r.status = "CORRECTED"
                session.add(
                    ExternalRecord(
                        source=r.source,
                        external_id=f"{r.external_id}/C",
                        transaction_ref=r.transaction_ref,
                        fund_code=r.fund_code,
                        amount=row.expected,
                        value_date=r.value_date,
                        status="ACTIVE",
                        channel="CORRECTION",
                        received_at=clock.now(),
                    )
                )
    elif row.action == "DISCARD_EXTERNAL":
        keep: set[str] = set()
        for r in sorted(records, key=lambda r: r.received_at):
            if row.type == "DUPLICATE_EXTERNAL" and r.source not in keep:
                keep.add(r.source)
                continue
            r.status = "DISCARDED"


def view(session: Session, row: Break) -> dict:
    reference = transaction.get(session, row.transaction_id)["reference"] if row.transaction_id else None
    fields = (
        "id",
        "number",
        "transaction_id",
        "type",
        "expected",
        "actual",
        "detail",
        "sources",
        "status",
        "action",
        "note",
        "assistant_run_id",
        "proposed_by",
        "proposed_at",
        "decided_by",
        "decided_at",
        "opened_at",
    )
    gap = row.actual - row.expected if row.actual is not None and row.expected is not None else None
    return {**{f: getattr(row, f) for f in fields}, "transaction_reference": reference, "difference": gap}


def breaks(session: Session, status: str | None = None, transaction_id: uuid.UUID | None = None) -> list[dict]:
    query = select(Break).order_by(Break.opened_at.desc()).limit(200)
    if status:
        query = query.where(Break.status == status)
    if transaction_id:
        query = query.where(Break.transaction_id == transaction_id)
    return [view(session, r) for r in session.scalars(query)]


def find_break(session: Session, key: str) -> dict:
    row = session.scalar(select(Break).where(Break.number == key.upper()))
    if row is None:
        try:
            row = session.get(Break, uuid.UUID(key))
        except ValueError:
            row = None
    if row is None:
        raise NotFound("No such break")
    return {**view(session, row), "external_history": external_for(session, str(row.transaction_id))}


def external_for(session: Session, ref: str) -> list[dict]:
    rows = session.scalars(
        select(ExternalRecord).where(ExternalRecord.transaction_ref == ref).order_by(ExternalRecord.received_at)
    )
    return [
        {
            k: getattr(r, k)
            for k in ("source", "external_id", "amount", "value_date", "status", "channel", "received_at")
        }
        for r in rows
    ]


def matches(session: Session, limit: int = 100) -> list[dict]:
    rows = session.scalars(select(Match).join(Run, Run.id == Match.run_id).order_by(Run.started_at.desc()).limit(limit))
    return [
        {
            "transaction_id": m.transaction_id,
            "outcome": m.outcome,
            "sources": m.sources,
            "run_id": m.run_id,
            "reference": transaction.get(session, m.transaction_id)["reference"],
        }
        for m in rows
    ]


def summary(session: Session) -> dict:
    runs = session.scalars(select(Run).where(Run.checked + Run.breaks > 0).order_by(Run.started_at.desc()).limit(20))
    by_type = session.execute(
        select(Break.type, func.count()).where(Break.status != "RESOLVED").group_by(Break.type)
    ).all()
    outcomes = session.execute(
        select(Match.outcome, func.count(func.distinct(Match.transaction_id))).group_by(Match.outcome)
    ).all()
    return {
        "runs": [
            {
                k: getattr(r, k)
                for k in (
                    "id",
                    "started_by",
                    "started_at",
                    "finished_at",
                    "checked",
                    "matched",
                    "in_transit",
                    "breaks",
                    "tolerance",
                    "cut_offs",
                )
            }
            for r in runs
        ],
        "open_breaks": dict(by_type),
        "outcomes": dict(outcomes),
        "resolved": session.scalar(select(func.count()).select_from(Break).where(Break.status == "RESOLVED")),
    }


# Files


def register_file(session: Session, **fields) -> ExternalFile:
    row = ExternalFile(id=uuid.uuid4(), received_at=clock.now(), **fields)
    session.add(row)
    session.flush()
    return row


def count_open(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Break).where(Break.status != "RESOLVED")) or 0


def file_already_loaded(session: Session, sha256: str) -> bool:
    query = select(ExternalFile.id).where(ExternalFile.sha256 == sha256, ExternalFile.status.in_(("LOADED", "PARTIAL")))
    return session.scalar(query) is not None


def files(session: Session) -> list[dict]:
    rows = session.scalars(select(ExternalFile).order_by(ExternalFile.received_at.desc()).limit(50))
    return [
        {
            k: getattr(r, k)
            for k in (
                "id",
                "filename",
                "sha256",
                "status",
                "record_count",
                "loaded_count",
                "control_total",
                "problems",
                "received_at",
            )
        }
        for r in rows
    ]
