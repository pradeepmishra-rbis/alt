"""HTTP API, version 1. Each route checks the caller, opens a scoped session and calls one service."""

import contextvars
import threading
import uuid
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from aitp import readmodels
from aitp.config import get_settings
from aitp.contexts.approval import service as approval
from aitp.contexts.assistant import service as assistant
from aitp.contexts.assistant.extraction import extract
from aitp.contexts.assistant.graph import Question
from aitp.contexts.assistant.knowledge import add_private_document
from aitp.contexts.assistant.tools import TOOLS
from aitp.contexts.document import service as document
from aitp.contexts.eligibility.rules import RULES
from aitp.contexts.investor import service as investor
from aitp.contexts.ledger import service as ledger
from aitp.contexts.position import service as position
from aitp.contexts.product import service as product
from aitp.contexts.reconciliation import service as reconciliation
from aitp.contexts.settlement import service as settlement
from aitp.contexts.transaction import service as transaction
from aitp.contexts.transaction.state_machine import TRANSITIONS
from aitp.partner import batch
from aitp.platform import audit, messaging
from aitp.platform.db import session_scope
from aitp.platform.errors import DomainError, NotFound
from aitp.platform.events import Line
from aitp.platform.idempotency import once
from aitp.platform.security import OPERATIONS, STAFF, CurrentUser, Principal, Role, allow

router = APIRouter(prefix="/api/v1")
R = Role


def scoped(principal: CurrentUser) -> Iterator[Session]:
    with session_scope(investor_id=principal.investor_id if principal.is_investor else None) as session:
        yield session


Db = Annotated[Session, Depends(scoped, scope="function")]  # commit before the response is sent
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=120)]
Staff = Annotated[Principal, Depends(allow(*STAFF))]
Anyone = Annotated[Principal, Depends(allow(*STAFF, R.INVESTOR))]
FinanceView = Annotated[Principal, Depends(allow(R.CONTROLLER, R.AUDITOR, *OPERATIONS))]


class Reason(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class Decision(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=500)


# Session


@router.get("/me", tags=["session"], summary="Who is signed in, and their roles")
def me(principal: CurrentUser) -> dict:
    return {
        "id": principal.subject,
        "name": principal.name,
        "roles": sorted(principal.roles),
        "investor_id": principal.investor_id,
    }


# Overview


@router.get("/dashboard", tags=["overview"], summary="Counts, totals, weekly commitments and open work")
def dashboard(db: Db, _: Staff) -> dict:
    return readmodels.dashboard(db)


@router.get("/alerts", tags=["overview"], summary="Recent alerts")
def alerts(db: Db, _: Staff) -> list[dict]:
    return readmodels.alerts(db)


# Investors


@router.get("/investors", tags=["investors"], summary="Investors, with personal data masked")
def investors(db: Db, principal: Anyone) -> list[dict]:
    if not principal.has(*OPERATIONS, R.COMPLIANCE, R.AUDITOR, R.INVESTOR):
        principal.require(R.COMPLIANCE)
    return [
        {
            **investor.masked(p).model_dump(),
            "cash": ledger.cash(db, p.accounts[0]["number"]) if not principal.has(R.COMPLIANCE) else None,
        }
        for p in investor.list_all(db)
    ]


@router.post("/investors", tags=["investors"], status_code=201, summary="Create a synthetic investor and account")
def create_investor(
    body: investor.NewInvestor, db: Db, key: Key, principal: Annotated[Principal, Depends(allow(R.OPS_ANALYST))]
) -> dict:
    return once(
        db,
        principal.subject,
        key,
        {"op": "investor", **body.model_dump(mode="json")},
        lambda: investor.masked(investor.create(db, body, principal)).model_dump(),
    )


class Kyc(BaseModel):
    status: Literal["VERIFIED", "REVIEW"]


@router.post(
    "/investors/{investor_id}/simulated-kyc",
    tags=["investors"],
    summary="Record the result of a simulated identity check",
)
def simulated_kyc(
    investor_id: uuid.UUID, body: Kyc, db: Db, principal: Annotated[Principal, Depends(allow(R.COMPLIANCE))]
) -> dict:
    return investor.masked(investor.set_kyc(db, investor_id, body.status, principal)).model_dump()


class Deposit(BaseModel):
    investor_account: str = Field(max_length=20)
    amount: Decimal = Field(gt=0, le=50_000_000, decimal_places=2)


@router.post("/simulated-deposits", tags=["investors"], status_code=202, summary="Add simulated cash to an account")
def simulated_deposit(
    body: Deposit, db: Db, key: Key, principal: Annotated[Principal, Depends(allow(R.OPS_ANALYST))]
) -> dict:
    """Adds pretend cash so demonstrations can recover from a shortfall."""
    if not get_settings().demo_mode:
        raise NotFound("Not available")
    if body.investor_account not in {a["number"] for p in investor.list_all(db) for a in p.accounts}:
        raise NotFound("No such account")

    def act() -> dict:
        reference = f"dep-{uuid.uuid4()}"
        ledger.deposit(db, body.investor_account, body.amount, reference, date.today())
        audit.record(
            db,
            f"account:{body.investor_account}",
            principal.subject,
            principal.role,
            "deposit.simulated",
            amount=body.amount,
            reference=reference,
        )
        return {"reference": reference, "status": "ACCEPTED"}

    return once(db, principal.subject, key, {"op": "deposit", **body.model_dump(mode="json")}, act)


# Products


@router.get("/funds", tags=["products"], summary="Funds and their latest NAV")
def funds(db: Db, _: Anyone) -> list[product.FundView]:
    return product.list_all(db)


@router.get("/funds/{code}", tags=["products"], summary="One fund with its NAV history")
def fund(code: str, db: Db, _: Anyone) -> product.FundView:
    return product.get(db, code)


class Nav(BaseModel):
    nav_per_unit: Decimal = Field(gt=0, decimal_places=6)
    valuation_date: date


@router.post("/funds/{code}/nav", tags=["products"], status_code=201, summary="Publish a NAV")
def publish_nav(
    code: str, body: Nav, db: Db, principal: Annotated[Principal, Depends(allow(R.CONTROLLER))]
) -> product.FundView:
    product.publish_nav(db, code, body.nav_per_unit, body.valuation_date)
    audit.record(db, f"fund:{code}", principal.subject, principal.role, "nav.published", **body.model_dump())
    return product.get(db, code)


# Transactions


@router.get("/transactions", tags=["transactions"], summary="Search subscriptions")
def transactions(
    db: Db,
    principal: Anyone,
    state: Annotated[list[str] | None, Query()] = None,
    fund_code: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    minimum: Decimal | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    owner = uuid.UUID(principal.investor_id) if principal.investor_id else None
    rows, total = transaction.search(
        db,
        states=state,
        fund_code=fund_code,
        text_query=q,
        minimum=minimum,
        investor_id=owner,
        limit=limit,
        offset=offset,
    )
    return {"items": readmodels.decorate(db, rows), "total": total}


@router.post("/transactions", tags=["transactions"], status_code=201, summary="Create a draft subscription")
def create_transaction(body: transaction.NewSubscription, db: Db, principal: Anyone, key: Key) -> dict:
    return once(
        db,
        principal.subject,
        key,
        {"op": "create", **body.model_dump(mode="json")},
        lambda: transaction.create(db, body, principal),
    )


@router.get(
    "/transactions/{transaction_id}",
    tags=["transactions"],
    summary="Everything about one subscription, and what the caller may do next",
)
def transaction_detail(transaction_id: uuid.UUID, db: Db, principal: Anyone) -> dict:
    found = readmodels.transaction_detail(db, principal, transaction_id)
    if found is None:
        raise NotFound("No such transaction")
    return found


@router.get(
    "/transactions/{transaction_id}/audit", tags=["transactions"], summary="Audit records, with the hash chain checked"
)
def transaction_audit(
    transaction_id: uuid.UUID,
    db: Db,
    _: Annotated[Principal, Depends(allow(R.AUDITOR, R.COMPLIANCE, R.CONTROLLER, R.OPS_MANAGER))],
) -> dict:
    transaction.get(db, transaction_id)
    return readmodels.audit_trail(db, transaction_id)


@router.post(
    "/transactions/{transaction_id}/sign",
    tags=["transactions"],
    summary="Record that the synthetic agreement was signed",
)
def sign(transaction_id: uuid.UUID, db: Db, principal: Anyone) -> dict:
    return transaction.sign_agreement(db, transaction_id, principal)


@router.post(
    "/transactions/{transaction_id}/submit", tags=["transactions"], status_code=202, summary="Submit for checks"
)
def submit(transaction_id: uuid.UUID, db: Db, principal: Anyone, key: Key) -> dict:
    return once(
        db,
        principal.subject,
        key,
        {"op": "submit", "id": str(transaction_id)},
        lambda: transaction.submit(db, transaction_id, principal),
    )


@router.post(
    "/transactions/{transaction_id}/cancel",
    tags=["transactions"],
    status_code=202,
    summary="Ask to cancel before settlement",
)
def cancel(transaction_id: uuid.UUID, body: Reason, db: Db, principal: Anyone) -> dict:
    return transaction.cancel(db, transaction_id, principal, body.reason)


@router.post(
    "/transactions/{transaction_id}/decision",
    tags=["transactions"],
    status_code=202,
    summary="Approve or reject. Needs a one-time code",
)
def decide(transaction_id: uuid.UUID, body: Decision, db: Db, principal: Staff) -> dict | None:
    transaction.get(db, transaction_id)
    approval.decide(db, principal, transaction_id, body.approve, body.reason)
    return approval.get(db, transaction_id)


@router.post(
    "/transactions/{transaction_id}/instruct",
    tags=["transactions"],
    status_code=202,
    summary="Release the settlement instruction. Needs a one-time code",
)
def instruct(transaction_id: uuid.UUID, db: Db, principal: Staff, key: Key) -> dict:
    principal.require_recent_code()
    return once(
        db,
        principal.subject,
        key,
        {"op": "instruct", "id": str(transaction_id)},
        lambda: transaction.instruct(db, transaction_id, principal),
    )


@router.post(
    "/transactions/{transaction_id}/accept-partial",
    tags=["transactions"],
    status_code=202,
    summary="Propose or confirm a partial settlement",
)
def accept_partial(transaction_id: uuid.UUID, db: Db, principal: Staff) -> dict:
    principal.require_recent_code()
    return transaction.accept_partial(db, transaction_id, principal)


@router.post(
    "/transactions/{transaction_id}/{action}",
    tags=["transactions"],
    status_code=202,
    summary="Re-evaluate, close, retry or abandon",
)
def repair(
    transaction_id: uuid.UUID,
    action: Literal["retry", "re-evaluate", "close", "abandon"],
    body: Reason,
    db: Db,
    principal: Staff,
) -> dict:
    act = {
        "retry": transaction.retry,
        "re-evaluate": transaction.re_evaluate,
        "close": transaction.close,
        "abandon": transaction.abandon,
    }[action]
    return act(db, transaction_id, principal, body.reason)


class NewDelegation(BaseModel):
    role: str
    to_user: str = Field(max_length=120)
    starts: date
    ends: date


@router.post("/delegations", tags=["transactions"], status_code=201, summary="Delegate approvals for a period")
def delegate(body: NewDelegation, db: Db, principal: Staff) -> dict:
    principal.require_recent_code()
    row = approval.delegate(db, principal, **body.model_dump())
    return {"id": row.id, **body.model_dump()}


# Ledger


@router.get("/ledger/journals", tags=["ledger"], summary="Posted journals")
def journals(
    db: Db,
    _: FinanceView,
    reference: Annotated[str | None, Query(max_length=64)] = None,
    account: str | None = None,
    purpose: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict]:
    if reference and (row := transaction.find_by_reference(db, reference)):
        reference = str(row["id"])
    return ledger.journals(db, reference=reference, account=account, purpose=purpose, limit=limit, offset=offset)


@router.get("/ledger/trial-balance", tags=["ledger"], summary="Trial balance, and whether it is even")
def trial_balance(db: Db, _: FinanceView) -> dict:
    return {**ledger.trial_balance(db), "matches_journals": ledger.stored_balances_match_journals(db)}


@router.get("/ledger/adjustments", tags=["ledger"], summary="Adjustment requests")
def adjustments(db: Db, _: FinanceView) -> list[dict]:
    return ledger.adjustments(db)


class NewAdjustment(BaseModel):
    reason: str = Field(min_length=5, max_length=500)
    journal_id: uuid.UUID | None = None
    lines: list[Line] | None = Field(default=None, max_length=20)


@router.post("/ledger/adjustments", tags=["ledger"], status_code=201, summary="Request a reversal or an adjustment")
def request_adjustment(body: NewAdjustment, db: Db, principal: Staff) -> dict:
    if bool(body.journal_id) == bool(body.lines):
        raise DomainError("Send either a journal to reverse or adjustment lines")
    row = ledger.request_adjustment(db, principal, reason=body.reason, journal_id=body.journal_id, lines=body.lines)
    return {"id": row.id, "status": row.status}


@router.post(
    "/ledger/adjustments/{request_id}/decision",
    tags=["ledger"],
    summary="Approve or refuse an adjustment. Needs a one-time code",
)
def decide_adjustment(request_id: uuid.UUID, body: Decision, db: Db, principal: Staff) -> dict:
    row = ledger.decide_adjustment(db, principal, request_id, body.approve)
    return {"id": row.id, "status": row.status}


# Positions


@router.get("/positions", tags=["positions"], summary="Positions: committed, called, funded and current value")
def positions(db: Db, principal: Anyone) -> list[dict]:
    if not principal.is_investor:
        principal.require(*OPERATIONS, R.CONTROLLER, R.SETTLEMENT, R.AUDITOR)
    names = investor.names(db)
    owner = uuid.UUID(principal.investor_id) if principal.investor_id else None
    return [{**p, "investor_name": names.get(p["investor_id"])} for p in position.list_all(db, owner)]


class NewActivity(BaseModel):
    kind: Literal["CAPITAL_CALL", "DISTRIBUTION"]
    amount: Decimal = Field(gt=0, decimal_places=2, max_digits=16)


@router.post(
    "/positions/{position_id}/activity",
    tags=["positions"],
    status_code=202,
    summary="Record a capital call or a distribution",
)
def position_activity(position_id: uuid.UUID, body: NewActivity, db: Db, principal: Staff, key: Key) -> dict:
    return once(
        db,
        principal.subject,
        key,
        {"op": "activity", "id": str(position_id), **body.model_dump(mode="json")},
        lambda: position.request_activity(db, principal, position_id, body.kind, body.amount),
    )


# Reconciliation

ReconView = Annotated[Principal, Depends(allow(*OPERATIONS, R.CONTROLLER, R.AUDITOR, R.SETTLEMENT))]


@router.get("/reconciliation", tags=["reconciliation"], summary="Matches, breaks, runs and files")
def reconciliation_summary(db: Db, _: ReconView) -> dict:
    return {
        **reconciliation.summary(db),
        "breaks": reconciliation.breaks(db),
        "files": reconciliation.files(db),
        "matches": reconciliation.matches(db),
        "resolutions": reconciliation.ACTIONS,
    }


@router.post("/reconciliation/runs", tags=["reconciliation"], status_code=201, summary="Run matching now")
def run_reconciliation(principal: ReconView) -> dict:
    principal.require(*OPERATIONS, R.CONTROLLER)
    from aitp.worker import pull_statement

    pull_statement()
    with session_scope() as session:
        return reconciliation.run(session, principal)


class Proposal(BaseModel):
    action: str
    note: str = Field(max_length=1000)
    assistant_run_id: uuid.UUID | None = None


@router.post(
    "/reconciliation/breaks/{break_id}/proposal", tags=["reconciliation"], summary="Propose how to resolve a break"
)
def propose(break_id: uuid.UUID, body: Proposal, db: Db, principal: ReconView) -> dict:
    return reconciliation.propose(db, principal, break_id, body.action, body.note, body.assistant_run_id)


@router.post(
    "/reconciliation/breaks/{break_id}/decision",
    tags=["reconciliation"],
    summary="Approve or refuse the proposal. Needs a one-time code",
)
def decide_break(break_id: uuid.UUID, body: Decision, db: Db, principal: ReconView) -> dict:
    return reconciliation.decide(db, principal, break_id, body.approve)


# Documents


@router.get("/documents", tags=["documents"], summary="Documents the caller may see")
def documents(db: Db, principal: Anyone, transaction_id: uuid.UUID | None = None) -> list[dict]:
    return document.list_for(db, principal, transaction_id=transaction_id)


@router.post("/documents", tags=["documents"], status_code=201, summary="Upload a synthetic document")
def upload(
    db: Db,
    principal: Anyone,
    file: Annotated[UploadFile, File()],
    kind: Annotated[str, Form()],
    title: Annotated[str, Form(max_length=200)],
    investor_id: Annotated[uuid.UUID, Form()],
    transaction_id: Annotated[uuid.UUID | None, Form()] = None,
    document_id: Annotated[uuid.UUID | None, Form()] = None,
) -> dict:
    content = file.file.read(get_settings().max_upload_bytes + 1)
    if transaction_id and transaction.get(db, transaction_id)["investor_id"] != investor_id:
        raise NotFound("No such transaction")
    investor.get(db, investor_id)
    saved = document.upload(
        db,
        principal,
        kind=kind,
        title=title,
        filename=file.filename or "file",
        content=content,
        investor_id=investor_id,
        transaction_id=transaction_id,
        document_id=document_id,
    )
    read = document.latest_text(db, principal, saved["id"])
    add_private_document(db, read)
    if kind == "SUBSCRIPTION_AGREEMENT":
        found = extract(read["text"])
        found.pop("values")
        document.save_extraction(db, saved["id"], found)
    return saved


@router.get("/documents/{document_id}/content", tags=["documents"], summary="Download a document version")
def download(document_id: uuid.UUID, db: Db, principal: Anyone) -> Response:
    content, media_type, name = document.download(db, principal, document_id)
    safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
    return Response(
        content,
        media_type=media_type,
        headers={"content-disposition": f'attachment; filename="{safe}"', "x-content-type-options": "nosniff"},
    )


# Assistant


@router.post("/assistant/questions", tags=["assistant"], status_code=202, summary="Ask the assistant")
def ask(body: Question, principal: Staff) -> dict:
    """Start an investigation and return at once. Read the question again to watch it and to get the answer."""
    run = assistant.start(principal, body)
    # Not a background task of the framework: that would hold this connection until the investigation ends.
    work = contextvars.copy_context().run
    threading.Thread(target=work, args=(assistant.carry_out, principal, run["id"], body), daemon=True).start()
    return run


@router.get("/assistant/questions/{run_id}", tags=["assistant"], summary="One question, its progress and its answer")
def conversation(run_id: uuid.UUID, db: Db, principal: Staff) -> dict:
    return assistant.view(db, run_id, principal)


@router.get("/assistant/questions", tags=["assistant"], summary="The caller's earlier questions")
def conversations(db: Db, principal: Staff) -> list[dict]:
    return assistant.recent(db, principal)


class Review(BaseModel):
    accept: bool
    note: str | None = Field(default=None, max_length=500)


@router.post("/assistant/questions/{run_id}/review", tags=["assistant"], summary="Accept or reject the advice")
def review(run_id: uuid.UUID, body: Review, principal: Staff) -> dict:
    return assistant.review(principal, run_id, body.accept, body.note)


# Partners

Partner = Annotated[Principal, Depends(allow(R.PARTNER))]


@router.post("/partner/settlement-replies", tags=["partners"], status_code=202, summary="Receive a sponsor's answer")
def settlement_reply(body: settlement.SponsorReply, _: Partner) -> dict:
    with session_scope() as session:
        return settlement.record_reply(session, body, "API")


@router.post("/partner/files", tags=["partners"], status_code=201, summary="Receive a batch file with its manifest")
def partner_file(
    _: Partner,
    file: Annotated[UploadFile, File()],
    sha256: Annotated[str, Form()],
    record_count: Annotated[int, Form()],
    amount_total: Annotated[str, Form()],
) -> dict:
    content = file.file.read(get_settings().max_upload_bytes + 1)
    if len(content) > get_settings().max_upload_bytes:
        raise DomainError("The file is too large", code="too_large")
    return batch.process(
        file.filename or "file", content, {"sha256": sha256, "record_count": record_count, "amount_total": amount_total}
    )


# Operations and controls

Operate = Annotated[Principal, Depends(allow(R.OPS_MANAGER))]


@router.get("/operations", tags=["operations"], summary="Queues, consumers and failed messages")
def operations(db: Db, _: Annotated[Principal, Depends(allow(*STAFF, R.ADMIN))]) -> dict:
    return readmodels.operations(db)


@router.post(
    "/operations/dead-letters/{letter_id}/replay",
    tags=["operations"],
    status_code=202,
    summary="Replay a failed message",
)
def replay_dead_letter(letter_id: uuid.UUID, db: Db, principal: Operate) -> dict:
    row = messaging.replay_dead_letter(db, letter_id, principal.subject)
    audit.record(db, f"event:{row.event_id}", principal.subject, principal.role, "dead_letter.replayed")
    return {"status": "QUEUED"}


@router.post(
    "/operations/events/{event_id}/redeliver",
    tags=["operations"],
    status_code=202,
    summary="Deliver an old message again, to show that repeats are ignored",
)
def redeliver(event_id: uuid.UUID, db: Db, principal: Operate) -> dict:
    """Send a published message again under the same ID, to show that repeats are ignored."""
    messaging.requeue(db, event_id)
    audit.record(db, f"event:{event_id}", principal.subject, principal.role, "event.redelivered")
    return {"status": "QUEUED"}


@router.get("/controls/report", tags=["operations"], summary="Synthetic control report over all transactions")
def control_report(db: Db, _: Annotated[Principal, Depends(allow(R.AUDITOR, R.COMPLIANCE, R.CONTROLLER))]) -> dict:
    return readmodels.regulatory_report(db)


@router.get("/architecture", tags=["operations"], summary="Live facts for the architecture screen")
def architecture(_: Anyone) -> dict:
    """Facts for the architecture screen, read from the running code rather than written by hand."""
    from aitp.workflow import CONSUMERS

    return {
        "transitions": [
            {"from": t.source, "to": t.target, "trigger": t.trigger, "roles": sorted(t.roles)} for t in TRANSITIONS
        ],
        "consumers": [{"name": c.name, "database_role": c.role, "handles": sorted(c.handlers)} for c in CONSUMERS],
        "tools": [{"name": t.name, "description": t.description, "roles": sorted(t.roles)} for t in TOOLS.values()],
        "rules": [{"code": code, "title": title} for code, title, _ in RULES],
        "assistant_model": get_settings().llm_model or "offline-deterministic",
    }
