"""Published interface of Eligibility and Suitability."""

import uuid
from dataclasses import asdict
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from aitp.contexts.eligibility import rules
from aitp.contexts.eligibility.models import EligibilityDecision
from aitp.contexts.investor import service as investor
from aitp.contexts.product import service as product
from aitp.platform import audit, clock
from aitp.platform.events import EligibilityOutcome, Envelope, emit
from aitp.platform.messaging import Consumer

consumer = Consumer("eligibility")


def facts_for(session: Session, subscription: dict) -> rules.Facts:
    from aitp.contexts.transaction import service as transaction

    who = investor.get(session, subscription["investor_id"])
    fund = product.get(session, subscription["fund_code"])
    committed = transaction.committed_totals(session, who.id, exclude=subscription["id"])
    account = next(a for a in who.accounts if a["number"] == subscription["investor_account"])
    return rules.Facts(
        as_of=clock.today(),
        commitment=subscription["commitment"],
        kyc_status=who.kyc_status,
        accredited=who.accredited,
        accreditation_expires=who.accreditation_expires,
        qualified_purchaser=who.qualified_purchaser,
        risk_class=who.risk_class,
        investable_assets=who.investable_assets,
        documents=tuple(who.documents_on_file),
        account_status=account["status"],
        agreement_signed=subscription["agreement_signed"],
        fund_status=fund.status,
        window_opens=fund.window_opens,
        window_closes=fund.window_closes,
        minimum=fund.minimum_investment,
        needs_qualified_purchaser=fund.requires_qualified_purchaser,
        fund_risk=fund.risk_level,
        committed_to_fund=committed.get(fund.code, Decimal(0)),
        committed_to_alternatives=sum(committed.values(), Decimal(0)),
    )


def preview(session: Session, subscription: dict) -> list[dict]:
    """Evaluate without recording a decision."""
    return [asdict(r) for r in rules.evaluate(facts_for(session, subscription))]


@consumer.on("EvaluateEligibility")
def evaluate(session: Session, event: Envelope) -> None:
    from aitp.contexts.transaction import service as transaction

    assert event.transaction_id
    facts = facts_for(session, transaction.get(session, event.transaction_id))
    results = rules.evaluate(facts)
    failed = [r for r in results if not r.passed]
    row = EligibilityDecision(
        id=uuid.uuid4(),
        transaction_id=event.transaction_id,
        rule_set=rules.RULE_SET,
        approved=not failed,
        results=[asdict(r) for r in results],
        inputs=rules.snapshot(facts),
        decided_at=clock.now(),
    )
    session.add(row)
    audit.record(
        session,
        f"transaction:{event.transaction_id}",
        "eligibility-rules",
        "system",
        "eligibility.passed" if not failed else "eligibility.failed",
        rule_set=rules.RULE_SET,
        failed=[r.rule for r in failed],
    )
    emit(
        session,
        "EligibilityRejected" if failed else "EligibilityValidated",
        EligibilityOutcome(decision_id=row.id, failed_rules=[f"{r.title}. {r.explanation}" for r in failed]),
        aggregate_id=row.id,
        cause=event,
    )


def latest(session: Session, transaction_id: uuid.UUID) -> dict | None:
    row = session.scalar(
        select(EligibilityDecision)
        .where(EligibilityDecision.transaction_id == transaction_id)
        .order_by(EligibilityDecision.decided_at.desc())
        .limit(1)
    )
    if row is None:
        return None
    return {k: getattr(row, k) for k in ("id", "rule_set", "approved", "results", "decided_at")}
