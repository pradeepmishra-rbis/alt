"""Screens that combine several contexts. Read-only, and built from each context's published interface."""

import uuid
from collections import Counter
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from aitp.contexts.approval import service as approval
from aitp.contexts.document import service as document
from aitp.contexts.eligibility import service as eligibility
from aitp.contexts.funding import service as funding
from aitp.contexts.investor import service as investor
from aitp.contexts.ledger import service as ledger
from aitp.contexts.product import service as product
from aitp.contexts.reconciliation import service as reconciliation
from aitp.contexts.settlement import service as settlement
from aitp.contexts.transaction import service as transaction
from aitp.contexts.transaction.state_machine import TERMINAL, State
from aitp.platform import audit, clock
from aitp.platform.models import Alert, DeadLetter, Inbox, Outbox
from aitp.platform.security import Principal, Role

DONE = (State.SETTLED, State.RECONCILIATION_PENDING, State.RECONCILED)


def decorate(session: Session, rows: list[dict]) -> list[dict]:
    people = investor.names(session)
    funds = {f.code: f for f in product.list_all(session)}
    return [
        {
            **r,
            "investor_name": people.get(r["investor_id"], "Unknown"),
            "fund_name": funds[r["fund_code"]].name,
            "asset_class": funds[r["fund_code"]].asset_class,
        }
        for r in rows
    ]


def dashboard(session: Session) -> dict:
    now = clock.now()
    rows = decorate(session, transaction.list_all(session))
    states = Counter(r["state"] for r in rows)
    settled = [r for r in rows if r["settled_at"]]
    finished = [r for r in rows if r["submitted_at"] and (r["settled_at"] or r["state"] in TERMINAL)]
    untouched = [r for r in finished if r["settled_at"] and not r["touched_by_hand"]]
    hours = [(r["settled_at"] - r["submitted_at"]).total_seconds() / 3600 for r in settled]
    weeks: dict[str, dict[str, Decimal]] = {}
    for back in range(11, -1, -1):
        start = (now - timedelta(weeks=back)).date()
        start -= timedelta(days=start.weekday())
        weeks[start.isoformat()] = {"submitted": Decimal(0), "settled": Decimal(0)}
    for r in rows:
        for stamp, name, value in (
            (r["submitted_at"], "submitted", r["commitment"]),
            (r["settled_at"], "settled", r["settled_commitment"]),
        ):
            if stamp:
                key = (stamp.date() - timedelta(days=stamp.date().weekday())).isoformat()
                if key in weeks:
                    weeks[key][name] += value
    by_class: dict[str, Decimal] = {}
    for r in settled:
        by_class[r["asset_class"]] = by_class.get(r["asset_class"], Decimal(0)) + r["settled_commitment"]
    open_breaks = [b for b in reconciliation.breaks(session) if b["status"] != "RESOLVED"]
    waiting = sorted(
        (r for r in rows if r["state"] in ("APPROVAL_PENDING", "EXCEPTION", "APPROVED", "ELIGIBILITY_REJECTED")),
        key=lambda r: r["updated_at"],
    )
    return {
        "as_of": now,
        "kpis": {
            "submitted_volume": sum((r["commitment"] for r in rows if r["submitted_at"]), Decimal(0)),
            "submitted_count": sum(1 for r in rows if r["submitted_at"]),
            "awaiting_approval": states[State.APPROVAL_PENDING],
            "funding_pending": states[State.FUNDING_PENDING]
            + sum(1 for r in rows if r["origin_state"] == State.FUNDING_PENDING),
            "settlement_pending": states[State.SETTLEMENT_PENDING] + states[State.APPROVED],
            "settled_volume": sum((r["settled_commitment"] for r in settled), Decimal(0)),
            "settled_cash": sum((r["settled_amount"] for r in settled), Decimal(0)),
            "settled_count": len(settled),
            "open_breaks": len(open_breaks),
            "exceptions": states[State.EXCEPTION],
            "stp_rate": round(len(untouched) / len(finished), 4) if finished else None,
            "average_hours": round(sum(hours) / len(hours), 1) if hours else None,
        },
        "definitions": {
            "stp_rate": "Settled without an exception or a manual repair, as a share of all submissions that ended or "
            "settled. Required approvals do not count as repairs.",
            "average_hours": "Mean time from submission to settlement.",
        },
        "by_state": [{"state": s.value, "count": states[s]} for s in State if states[s]],
        "weekly": [{"week": k, **v} for k, v in weeks.items()],
        "by_asset_class": [{"asset_class": k, "value": v} for k, v in sorted(by_class.items(), key=lambda x: -x[1])],
        "attention": waiting[:8],
        "alerts": alerts(session, 8),
    }


def alerts(session: Session, limit: int = 50) -> list[dict]:
    rows = session.scalars(select(Alert).order_by(Alert.raised_at.desc()).limit(limit))
    return [
        {
            k: getattr(a, k)
            for k in (
                "id",
                "severity",
                "category",
                "message",
                "transaction_id",
                "raised_at",
                "acknowledged_at",
                "acknowledged_by",
            )
        }
        for a in rows
    ]


def transaction_detail(session: Session, principal: Principal, transaction_id: uuid.UUID) -> dict | None:
    row = transaction.get(session, transaction_id)
    if not principal.may_see_investor(row["investor_id"]):
        return None
    [row] = decorate(session, [row])
    staff = not principal.is_investor
    detail = {
        **row,
        "timeline": transaction.timeline(session, transaction_id),
        "eligibility": eligibility.latest(session, transaction_id),
        "funding": funding.get(session, transaction_id),
        "approval": approval.get(session, transaction_id),
        "settlement": settlement.get(session, transaction_id),
        "documents": document.list_for(session, principal, transaction_id=transaction_id),
        "journals": ledger.journals(session, reference=str(transaction_id)) if staff else [],
        "breaks": reconciliation.breaks(session, transaction_id=transaction_id) if staff else [],
        "external_records": reconciliation.external_for(session, str(transaction_id)) if staff else [],
        "messages": messages(session, transaction_id) if staff else [],
        "actions": available_actions(
            row, principal, settlement.get(session, transaction_id), approval.get(session, transaction_id)
        ),
    }
    if not staff:
        detail["makers"] = []
        for change in detail["timeline"]:
            if change["actor"] != principal.subject:
                change["actor_name"] = "Platform team" if change["actor"] != "system" else change["actor_name"]
                change["actor"] = "platform"
        if detail["approval"]:
            detail["approval"] = {"status": detail["approval"]["status"]}
    return detail


def available_actions(row: dict, who: Principal, sent: dict | None, asked: dict | None) -> list[str]:
    """What to offer on screen. The server checks everything again when an action is used."""
    state, own = row["state"], who.subject in row["makers"]
    actions = []
    if who.has(Role.INVESTOR, Role.OPS_ANALYST):
        if state == "DRAFT":
            actions += ["submit"] if row["agreement_signed"] else ["sign"]
        if state in ("DRAFT", "SUBMITTED", "ELIGIBILITY_PENDING", "FUNDING_PENDING", "APPROVAL_PENDING", "APPROVED"):
            actions.append("cancel")
    if who.has(Role.OPS_ANALYST) and state == "ELIGIBILITY_REJECTED":
        actions += ["re_evaluate", "close"]
    if state == "APPROVAL_PENDING" and asked and not own and any(r in who.roles for r in asked["waiting_for"]):
        actions += ["approve", "reject"]
    if who.has(Role.SETTLEMENT) and state == "APPROVED" and not own:
        actions.append("instruct")
    partial = state == "EXCEPTION" and sent and sent["status"] == "PARTIAL"
    if partial and who.has(Role.SETTLEMENT) and not row["partial_proposed_by"]:
        actions.append("accept_partial")
    if partial and who.has(Role.OPS_MANAGER) and row["partial_proposed_by"]:
        actions.append("accept_partial")
    if who.has(Role.OPS_MANAGER) and state == "EXCEPTION" and not partial:
        actions.append("retry")
        if row["origin_state"] != "RECONCILIATION_PENDING":
            actions.append("abandon")
    return actions


def messages(session: Session, transaction_id: uuid.UUID) -> list[dict]:
    """Every message about a transaction, with who handled it and how many repeats were ignored."""
    seen: dict[uuid.UUID, list[dict]] = {}
    for i in session.scalars(select(Inbox).where(Inbox.transaction_id == transaction_id).order_by(Inbox.processed_at)):
        seen.setdefault(i.event_id, []).append(
            {
                "consumer": i.consumer,
                "processed_at": i.processed_at,
                "duplicates_ignored": i.duplicates_ignored,
                "last_duplicate_at": i.last_duplicate_at,
            }
        )
    return [
        {
            "event_id": o.event_id,
            "event_type": o.event_type,
            "kind": o.envelope["kind"],
            "created_at": o.created_at,
            "published_at": o.published_at,
            "causation_id": o.envelope["causation_id"],
            "correlation_id": o.envelope["correlation_id"],
            "payload": o.envelope["payload"],
            "handled_by": seen.get(o.event_id, []),
        }
        for o in session.scalars(select(Outbox).where(Outbox.transaction_id == transaction_id).order_by(Outbox.id))
    ]


def operations(session: Session) -> dict:
    """Health of the event backbone."""
    now = clock.now()
    pending = session.execute(
        select(func.count(), func.min(Outbox.created_at)).where(Outbox.published_at.is_(None))
    ).one()
    letters = session.scalars(select(DeadLetter).order_by(DeadLetter.failed_at.desc()).limit(50))
    busy = session.execute(
        select(Inbox.consumer, func.count(), func.sum(Inbox.duplicates_ignored), func.max(Inbox.processed_at))
        .group_by(Inbox.consumer)
        .order_by(Inbox.consumer)
    )
    slow = session.execute(
        text(
            "SELECT percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM i.processed_at - o.created_at)) "
            "FROM platform.inbox i JOIN platform.outbox o USING (event_id) "
            "WHERE o.created_at > now() - interval '1 hour' AND i.duplicates_ignored = 0"
        )
    ).scalar()
    return {
        "outbox_waiting": pending[0],
        "oldest_waiting_seconds": (now - pending[1]).total_seconds() if pending[1] else 0,
        "dead_letters_open": session.scalar(select(func.count(DeadLetter.id)).where(DeadLetter.replayed_at.is_(None))),
        "event_p95_seconds": round(float(slow), 3) if slow is not None else None,
        "consumers": [{"name": c, "handled": n, "duplicates_ignored": int(d or 0), "last": at} for c, n, d, at in busy],
        "dead_letters": [
            {
                k: getattr(d, k)
                for k in (
                    "id",
                    "consumer",
                    "event_id",
                    "event_type",
                    "transaction_id",
                    "error",
                    "attempts",
                    "failed_at",
                    "replayed_at",
                    "replayed_by",
                )
            }
            for d in letters
        ],
        "slo": [  # Demonstration targets, not commitments.
            {"name": "API availability", "target": "99.9% of requests a month"},
            {"name": "Submission response", "target": "95% within 500 ms"},
            {"name": "Event handling", "target": "95% within 5 s"},
            {"name": "Reconciliation", "target": "Complete by 7:00 on the next business day"},
            {"name": "Recovery from a processing failure", "target": "Dead letters reviewed within 1 hour"},
        ],
    }


def audit_trail(session: Session, transaction_id: uuid.UUID) -> dict:
    stream = f"transaction:{transaction_id}"
    fields = ("seq", "at", "actor", "role", "action", "detail", "correlation_id", "hash")
    return {
        "intact": audit.verify(session, stream),
        "records": [{f: getattr(r, f) for f in fields} for r in audit.history(session, stream)],
    }


def regulatory_report(session: Session) -> dict:
    """A synthetic control report. It imitates the shape of regulatory reporting and is not a filing."""
    rows = transaction.list_all(session)
    problems = []
    for r in rows:
        if r["settled_at"]:
            asked = approval.get(session, r["id"])
            decided = eligibility.latest(session, r["id"])
            if not asked or asked["waiting_for"] or asked["status"] != "APPROVED":
                problems.append(f"{r['reference']}: settled without full approval")
            if not decided or not decided["approved"]:
                problems.append(f"{r['reference']}: settled without a passing eligibility decision")
            if asked and {d["decided_by"] for d in asked["decisions"]} & set(r["makers"]):
                problems.append(f"{r['reference']}: approved by a preparer")
        if not audit.verify(session, f"transaction:{r['id']}"):
            problems.append(f"{r['reference']}: audit chain is broken")
    balance = ledger.trial_balance(session)
    checks = [
        ("Trial balance is even", balance["balanced"]),
        ("Stored balances equal the sum of journals", ledger.stored_balances_match_journals(session)),
        ("Settled transactions were approved, eligible and independently reviewed; audit chains intact", not problems),
    ]
    return {
        "title": "Synthetic control report",
        "notice": "Demonstration only. Not a regulatory filing.",
        "generated_at": clock.now(),
        "transactions_checked": len(rows),
        "checks": [{"control": c, "passed": bool(ok)} for c, ok in checks],
        "problems": problems,
        "rejections": Counter(r["state"] for r in rows if r["state"] in ("REJECTED", "ELIGIBILITY_REJECTED")),
    }
