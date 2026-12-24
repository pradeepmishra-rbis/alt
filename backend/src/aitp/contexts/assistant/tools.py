"""Business tools for the assistant. All are read-only, and each checks the caller's own permissions.

The MCP server exposes exactly this list. There is no tool that posts, approves, releases or instructs.
"""

import inspect
import json
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError, create_model
from sqlalchemy.orm import Session

from aitp.contexts.approval import service as approval
from aitp.contexts.assistant import extraction, knowledge
from aitp.contexts.document import service as document
from aitp.contexts.eligibility import service as eligibility
from aitp.contexts.funding import service as funding
from aitp.contexts.investor import service as investor
from aitp.contexts.ledger import service as ledger
from aitp.contexts.position import service as position
from aitp.contexts.product import service as product
from aitp.contexts.reconciliation import service as reconciliation
from aitp.contexts.settlement import service as settlement
from aitp.contexts.transaction import service as transaction
from aitp.contexts.transaction.state_machine import TERMINAL
from aitp.platform import audit, clock
from aitp.platform.db import session_scope
from aitp.platform.errors import DomainError, NotFound
from aitp.platform.security import OPERATIONS, STAFF, Principal, Role
from aitp.platform.telemetry import AI_TOOLS

R = Role
LONGEST_TEXT = 60_000  # characters, about 25 pages


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    roles: frozenset[Role]
    run: Callable[..., Any]


TOOLS: dict[str, Tool] = {}


def tool(*roles: Role):
    def register(fn):
        TOOLS[fn.__name__] = Tool(fn.__name__, inspect.getdoc(fn) or "", frozenset(roles), fn)
        return fn

    return register


@dataclass(frozen=True)
class Caller:
    session: Session
    principal: Principal


def arguments_of(entry: Tool) -> type[BaseModel]:
    parameters = list(inspect.signature(entry.run).parameters.values())[1:]
    fields = {p.name: (p.annotation, ... if p.default is p.empty else p.default) for p in parameters}
    return create_model(entry.name, **fields)  # type: ignore[call-overload,no-any-return]


def call_tool(principal: Principal, name: str, arguments: dict[str, Any]) -> dict:
    """Check permission, run in a scope limited to the caller, and record the call either way."""
    chosen = TOOLS.get(name)
    outcome = "error"
    try:
        if chosen is None:
            raise NotFound(f"No such tool: {name}")
        principal.require(*chosen.roles)
        try:
            checked = arguments_of(chosen)(**arguments).model_dump()
        except ValidationError as error:
            fields = ", ".join(str(e["loc"][0]) for e in error.errors() if e["loc"])
            raise DomainError(f"Check these arguments: {fields}", code="invalid_arguments") from error
        with session_scope(investor_id=principal.investor_id if principal.is_investor else None) as session:
            result = chosen.run(Caller(session, principal), **checked)
        outcome = "ok"
        return json.loads(json.dumps(result, default=str))
    except DomainError as error:
        outcome = error.code
        raise
    finally:
        AI_TOOLS.labels(name if chosen else "unknown", outcome).inc()
        with session_scope() as session:
            audit.record(
                session,
                f"ai:{principal.subject}",
                principal.subject,
                principal.role,
                "assistant.tool_call",
                tool=name[:80],
                arguments={k: str(v)[:200] for k, v in arguments.items()},
                outcome=outcome,
            )


def _transaction(c: Caller, key: str) -> dict:
    row = transaction.find_by_reference(c.session, key)
    if row is None:
        try:
            row = transaction.get(c.session, uuid.UUID(key))
        except ValueError:
            row = None
    if row is None or not c.principal.may_see_investor(row["investor_id"]):
        raise NotFound(f"No transaction {key[:40]} that you can see")
    return row


@tool(*OPERATIONS, R.COMPLIANCE, R.AUDITOR, R.INVESTOR)
def get_investor_profile(c: Caller, investor_id: uuid.UUID) -> dict:
    """Investor profile with personal data masked."""
    if not c.principal.may_see_investor(investor_id):
        raise NotFound("No investor that you can see")
    return investor.masked(investor.get(c.session, investor_id)).model_dump()


@tool(*STAFF, R.INVESTOR)
def get_investment_product(c: Caller, fund_code: str) -> dict:
    """Fund terms, subscription window and latest NAV."""
    return product.get(c.session, fund_code.upper()).model_dump(exclude={"nav_history"})


@tool(*STAFF, R.INVESTOR)
def get_transaction_status(c: Caller, transaction_ref: str | None = None) -> dict:
    """Current state, reason and next step of one transaction. Without a reference, an overview of open work."""
    if transaction_ref is None:
        owner = uuid.UUID(c.principal.investor_id) if c.principal.investor_id else None
        rows, _ = transaction.search(c.session, investor_id=owner, limit=200)
        waiting = sorted((r for r in rows if r["state"] not in TERMINAL), key=lambda r: r["updated_at"])
        return {
            "open_by_state": Counter(r["state"] for r in waiting),
            "oldest_waiting": [
                {
                    "reference": r["reference"],
                    "state": r["state"],
                    "since": r["updated_at"],
                    "reason": r["status_reason"],
                }
                for r in waiting[:5]
            ],
        }
    row = _transaction(c, transaction_ref)
    keep = (
        "id",
        "reference",
        "state",
        "origin_state",
        "status_reason",
        "undo_status",
        "fund_code",
        "commitment",
        "amount_due",
        "settled_amount",
        "investor_id",
        "investor_account",
        "updated_at",
        "deadline_at",
        "deadline_action",
        "touched_by_hand",
    )
    return {k: row[k] for k in keep}


@tool(*STAFF, R.INVESTOR)
def get_transaction_history(c: Caller, transaction_ref: str) -> dict:
    """Every state change with its time, actor and reason."""
    row = _transaction(c, transaction_ref)
    return {"reference": row["reference"], "changes": transaction.timeline(c.session, row["id"])}


@tool(*OPERATIONS, R.COMPLIANCE)
def check_eligibility(c: Caller, transaction_ref: str) -> dict:
    """The recorded eligibility decision, and a trial evaluation on current data. Records nothing."""
    row = _transaction(c, transaction_ref)
    return {
        "reference": row["reference"],
        "recorded": eligibility.latest(c.session, row["id"]),
        "trial_on_current_data": eligibility.preview(c.session, row),
        "decision_recorded": False,
    }


@tool(*OPERATIONS, R.SETTLEMENT, R.CONTROLLER, R.INVESTOR)
def get_funding_status(c: Caller, transaction_ref: str) -> dict:
    """Cash reservation for a transaction and the account's available cash."""
    row = _transaction(c, transaction_ref)
    held = funding.get(c.session, row["id"])
    available = ledger.available_cash(c.session, row["investor_account"])
    return {
        "reference": row["reference"],
        "amount_due": row["amount_due"],
        "available_cash": available,
        "shortfall": max(Decimal(0), row["amount_due"] - available) if held and held.status == "REFUSED" else 0,
        "reservation": held.model_dump() if held else None,
    }


@tool(*OPERATIONS, R.COMPLIANCE, R.CONTROLLER, R.AUDITOR)
def get_approval_history(c: Caller, transaction_ref: str) -> dict:
    """Required approvals, decisions and who is still needed."""
    row = _transaction(c, transaction_ref)
    return {"reference": row["reference"], "approval": approval.get(c.session, row["id"])}


@tool(*OPERATIONS, R.SETTLEMENT, R.CONTROLLER, R.INVESTOR)
def get_settlement_status(c: Caller, transaction_ref: str) -> dict:
    """Settlement instruction and the sponsor's answer."""
    row = _transaction(c, transaction_ref)
    return {"reference": row["reference"], "settlement": settlement.get(c.session, row["id"])}


@tool(*OPERATIONS, R.CONTROLLER, R.AUDITOR, R.INVESTOR)
def get_investor_positions(c: Caller, investor_id: uuid.UUID) -> dict:
    """Positions with committed, funded and current value kept separate."""
    if not c.principal.may_see_investor(investor_id):
        raise NotFound("No investor that you can see")
    return {"positions": position.list_all(c.session, investor_id)}


@tool(R.CONTROLLER, R.AUDITOR)
def get_ledger_entries(c: Caller, transaction_ref: str) -> dict:
    """Posted journals for a transaction."""
    row = _transaction(c, transaction_ref)
    return {"reference": row["reference"], "journals": ledger.journals(c.session, reference=str(row["id"]))}


@tool(*OPERATIONS, R.CONTROLLER)
def run_reconciliation(c: Caller) -> dict:
    """Preview matching for transactions waiting to be reconciled. Saves no run and opens no break."""
    return reconciliation.preview(c.session)


@tool(*OPERATIONS, R.CONTROLLER, R.AUDITOR)
def investigate_reconciliation_break(
    c: Caller, break_ref: str | None = None, transaction_ref: str | None = None
) -> dict:
    """The five source records of a break side by side. Without a reference, the list of open breaks."""
    if break_ref:
        return reconciliation.find_break(c.session, break_ref)
    if transaction_ref:
        rows = reconciliation.breaks(c.session, transaction_id=_transaction(c, transaction_ref)["id"])
        if not rows:
            raise NotFound("That transaction has no reconciliation break")
        return reconciliation.find_break(c.session, rows[0]["number"])
    keep = ("number", "type", "expected", "actual", "difference", "status", "transaction_reference", "detail")
    rows = [b for b in reconciliation.breaks(c.session) if b["status"] != "RESOLVED"]
    return {"open": [{k: b[k] for k in keep} for b in rows]}


@tool(*STAFF, R.INVESTOR)
def search_fund_documents(c: Caller, query: str, kinds: list[str] | None = None, fund_code: str | None = None) -> dict:
    """Search policies, procedures and fund documents. Returns cited passages and a confidence level."""
    return knowledge.search(c.session, c.principal, query[:500], kinds, fund_code)


@tool(*OPERATIONS, R.COMPLIANCE, R.INVESTOR)
def get_document_fields(c: Caller, document_id: uuid.UUID) -> dict:
    """Fields read from an uploaded subscription agreement, what is missing, and differences from the record."""
    doc = document.latest_text(c.session, c.principal, document_id)
    if doc["kind"] != "SUBSCRIPTION_AGREEMENT":
        raise DomainError("Field reading supports subscription agreements only", code="unsupported_document")
    result = extraction.extract(doc["text"])
    who = investor.get(c.session, doc["investor_id"]) if doc["investor_id"] else None
    row = transaction.get(c.session, doc["transaction_id"]) if doc["transaction_id"] else None
    differences = extraction.compare(
        result["values"],
        clock.today(),
        name=who.legal_name if who else None,
        accounts=[a["number"] for a in who.accounts] if who else [],
        fund=product.get(c.session, row["fund_code"]).name if row else None,
        commitment=row["commitment"] if row else None,
    )
    result.pop("values")
    return {
        "document": {k: doc[k] for k in ("id", "title", "version")},
        **result,
        "differences": differences,
        "complete": not result["missing"] and not differences,
    }


READERS = (*OPERATIONS, R.COMPLIANCE, R.CONTROLLER, R.INVESTOR)


@tool(*READERS)
def list_documents(c: Caller, transaction_ref: str) -> dict:
    """The files kept for a transaction and for its investor: ID, type, title and date. Not their text."""
    row = _transaction(c, transaction_ref)
    files = document.list_for(c.session, c.principal, investor_id=row["investor_id"])
    mine = [f for f in files if f["transaction_id"] in (None, row["id"])]
    return {
        "reference": row["reference"],
        "documents": [
            {
                **{k: f[k] for k in ("id", "kind", "title", "created_at")},
                "filed_under_this_transaction": f["transaction_id"] == row["id"],
            }
            for f in mine[:20]
        ],
    }


@tool(*READERS)
def get_document_text(c: Caller, document_id: uuid.UUID) -> dict:
    """The text of an agreement or a settlement confirmation with tax IDs and emails hidden, and the related record."""
    doc = document.latest_text(c.session, c.principal, document_id)
    if doc["kind"] not in ("SUBSCRIPTION_AGREEMENT", "SETTLEMENT_CONFIRMATION"):
        raise DomainError("Only agreements and settlement confirmations can be read", code="unsupported_document")
    if len(doc["text"]) > LONGEST_TEXT:
        raise DomainError("The document is too long to read", code="too_large")
    text, tax_id = extraction.without_personal_data(doc["text"])
    who = investor.get(c.session, doc["investor_id"]) if doc["investor_id"] else None
    row = transaction.get(c.session, doc["transaction_id"]) if doc["transaction_id"] else None
    return {
        "document": {k: doc[k] for k in ("id", "title", "version", "kind")},
        "text": text,
        "tax_id": tax_id,
        "instruction_like_text": extraction.instruction_like(text),
        "record": {
            "name": who.legal_name if who else None,
            "accounts": [a["number"] for a in who.accounts] if who else [],
            "fund": product.get(c.session, row["fund_code"]).name if row else None,
            "commitment": row["commitment"] if row else None,
            "reference": row["reference"] if row else None,
            "amount_due": row["amount_due"] if row else None,
        },
    }
