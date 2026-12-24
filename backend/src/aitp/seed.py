"""Synthetic data. History is produced by running real subscriptions through the workflow with the clock moved back."""

import logging
import random
import time
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from aitp.contexts.approval import service as approval
from aitp.contexts.assistant import knowledge
from aitp.contexts.assistant.extraction import extract
from aitp.contexts.document import service as document
from aitp.contexts.eligibility.rules import REQUIRED_DOCUMENTS
from aitp.contexts.investor import service as investor
from aitp.contexts.ledger import service as ledger
from aitp.contexts.position import service as position
from aitp.contexts.product import service as product
from aitp.contexts.reconciliation import service as reconciliation
from aitp.contexts.transaction import service as transaction
from aitp.contexts.transaction.state_machine import State
from aitp.demo_idp import PERSONAS
from aitp.partner.local import LocalSponsor
from aitp.partner.sponsor import use_sponsor
from aitp.platform import clock, telemetry
from aitp.platform.db import session_scope
from aitp.platform.messaging import drain
from aitp.platform.models import Outbox
from aitp.platform.security import SYSTEM, Principal, Role
from aitp.workflow import CONSUMERS

log = logging.getLogger("aitp.seed")
D = Decimal

FUNDS = [
    # code, name, class, sponsor, minimum, first call, qualified purchaser, risk, status, lock-up, first NAV, growth
    (
        "NGP4",
        "Nettlemark Growth Partners IV",
        "PRIVATE_EQUITY",
        ("NETTLEMARK", "Nettlemark Capital"),
        100000,
        "0.25",
        False,
        "AGGRESSIVE",
        "OPEN",
        120,
        "100.00",
        "0.012",
    ),
    (
        "HBC2",
        "Hollowbrook Buyout Fund II",
        "PRIVATE_EQUITY",
        ("HOLLOWBROOK", "Hollowbrook Partners"),
        500000,
        "0.20",
        True,
        "AGGRESSIVE",
        "OPEN",
        120,
        "112.40",
        "0.009",
    ),
    (
        "CSD1",
        "Cobblestow Direct Lending",
        "PRIVATE_CREDIT",
        ("COBBLESTOW", "Cobblestow Credit"),
        50000,
        "1.00",
        False,
        "MODERATE",
        "OPEN",
        24,
        "25.10",
        "0.004",
    ),
    (
        "MPC3",
        "Marlowe Pike Credit Opportunities III",
        "PRIVATE_CREDIT",
        ("MARLOWE", "Marlowe Pike"),
        250000,
        "0.50",
        True,
        "MODERATE",
        "OPEN",
        60,
        "51.75",
        "0.005",
    ),
    (
        "TRE5",
        "Tamberline Real Estate Income V",
        "REAL_ESTATE",
        ("TAMBERLINE", "Tamberline Property Group"),
        25000,
        "1.00",
        False,
        "MODERATE",
        "OPEN",
        12,
        "10.32",
        "0.003",
    ),
    (
        "OLF2",
        "Oxmere Logistics Fund II",
        "REAL_ESTATE",
        ("OXMERE", "Oxmere Real Assets"),
        100000,
        "0.40",
        False,
        "MODERATE",
        "OPEN",
        84,
        "104.80",
        "-0.004",
    ),
    (
        "SVX1",
        "Saltvine Ventures Early Stage I",
        "VENTURE_CAPITAL",
        ("SALTVINE", "Saltvine Ventures"),
        100000,
        "0.15",
        False,
        "AGGRESSIVE",
        "OPEN",
        120,
        "98.10",
        "0.016",
    ),
    (
        "BLV3",
        "Bluehollow Venture Growth III",
        "VENTURE_CAPITAL",
        ("BLUEHOLLOW", "Bluehollow Ventures"),
        250000,
        "0.25",
        True,
        "AGGRESSIVE",
        "CLOSED",
        120,
        "131.20",
        "0.006",
    ),
]
SUMMARIES = {
    "PRIVATE_EQUITY": "Buys and builds mid-sized private companies.",
    "PRIVATE_CREDIT": "Lends directly to private companies at floating rates.",
    "REAL_ESTATE": "Owns income-producing property.",
    "VENTURE_CAPITAL": "Backs young technology companies.",
}
INVESTORS = [
    # name, kind, risk, income, net worth, investable, accredited, qualified purchaser, cash
    ("Eleanor Whitfield", "INDIVIDUAL", "AGGRESSIVE", 620000, 8400000, 5200000, True, True, 2000000),
    ("Ravi Menon", "INDIVIDUAL", "AGGRESSIVE", 310000, 2300000, 1600000, True, False, 60000),
    ("Whitfield Family Trust", "ENTITY", "MODERATE", 0, 21000000, 16500000, True, True, 4200000),
    ("Larkspur Endowment", "ENTITY", "AGGRESSIVE", 0, 64000000, 52000000, True, True, 9500000),
    ("Daniel Achterberg", "INDIVIDUAL", "MODERATE", 280000, 1900000, 1250000, True, False, 420000),
    ("Mei-Ling Chau", "INDIVIDUAL", "AGGRESSIVE", 540000, 7100000, 5600000, True, True, 1800000),
    ("Joaquin Barrera", "INDIVIDUAL", "MODERATE", 240000, 1500000, 900000, True, False, 310000),
    ("Tidewater Pension Plan", "ENTITY", "MODERATE", 0, 118000000, 97000000, True, True, 14000000),
    ("Amara Osei", "INDIVIDUAL", "AGGRESSIVE", 410000, 3900000, 2700000, True, False, 900000),
    ("Sofia Lindqvist", "INDIVIDUAL", "MODERATE", 350000, 6200000, 5100000, True, True, 1300000),
    ("Kestrel Holdings LLC", "ENTITY", "AGGRESSIVE", 0, 15500000, 11000000, True, True, 3600000),
    ("Paul Devereux", "INDIVIDUAL", "CONSERVATIVE", 150000, 700000, 400000, False, False, 180000),
]


def as_persona(user: str) -> Principal:
    p = PERSONAS[user]
    return Principal(p.id, p.name, frozenset(Role(r) for r in p.roles), p.investor_id, strong_auth_at=int(time.time()))


def reference_data() -> None:
    today = clock.today()
    with session_scope() as session:
        for code, name, kind, sponsor, minimum, call, qp, risk, status, lock, nav, growth in FUNDS:
            value = D(nav)
            product.create(
                session,
                sponsor[1],
                value,
                today - timedelta(days=180),
                code=code,
                name=name,
                asset_class=kind,
                sponsor_code=sponsor[0],
                minimum_investment=D(minimum),
                initial_call_pct=D(call),
                requires_qualified_purchaser=qp,
                risk_level=risk,
                status=status,
                window_opens=today - timedelta(days=150),
                window_closes=today + timedelta(days=75) if status == "OPEN" else today - timedelta(days=20),
                liquidity="Quarterly, subject to limits" if lock <= 24 else "None until the fund ends",
                lockup_months=lock,
                units_outstanding=D(random.Random(code).randrange(2_000_000, 9_000_000)),
                summary=SUMMARIES[kind],
            )
            wobble = random.Random(code + "nav")
            for month in range(1, 6):
                value = (value * (1 + D(growth) + D(str(round(wobble.uniform(-0.006, 0.006), 4))))).quantize(
                    D("0.0001")
                )
                product.publish_nav(session, code, value, today - timedelta(days=180 - 30 * month))
        for n, (name, kind, risk, income, worth, assets, accredited, qp, cash) in enumerate(INVESTORS):
            fixed = {0: PERSONAS["eleanor"].investor_id, 1: PERSONAS["ravi"].investor_id}.get(n)
            who = investor.create(
                session,
                investor.NewInvestor(
                    legal_name=name,
                    kind=kind,  # type: ignore[arg-type]
                    email=f"{name.split()[0].lower()}@example.com",
                    tax_id=f"000-00-{1000 + n}",
                    risk_class=risk,  # type: ignore[arg-type]
                    annual_income=D(income),
                    net_worth=D(worth),
                    investable_assets=D(assets),
                    accredited=accredited,
                    qualified_purchaser=qp,
                    accreditation_expires=today + timedelta(days=400) if accredited else None,
                    documents_on_file=list(REQUIRED_DOCUMENTS) if accredited else ["TAX_FORM"],
                ),
                SYSTEM,
                kyc_status="VERIFIED",
                investor_id=uuid.UUID(fixed) if fixed else None,
            )
            ledger.deposit(session, who.accounts[0]["number"], D(cash), f"seed-deposit-{n}", today)
    drain(CONSUMERS)


def _walk(
    sponsor: LocalSponsor,
    who: investor.InvestorProfile,
    fund: product.FundView,
    amount: D,
    stop: str | None,
    mode: str,
    rng: random.Random,
) -> None:
    analyst = as_persona("priya")
    with session_scope() as session:
        row = transaction.create(
            session,
            transaction.NewSubscription(
                investor_id=who.id,
                investor_account=who.accounts[0]["number"],
                fund_code=fund.code,
                commitment=amount,
                agreement_signed=True,
            ),
            analyst,
        )
        sponsor.book.modes[str(row["id"])] = mode  # type: ignore[assignment]
        transaction.submit(session, row["id"], analyst)
    clock.advance(timedelta(minutes=rng.randint(1, 5)))
    drain(CONSUMERS)
    if stop == "approval":
        return
    clock.advance(timedelta(hours=rng.uniform(1, 22)))
    for user in ("marcus", "helena", "grace"):
        with session_scope() as session:
            request = approval.get(session, row["id"])
            role = PERSONAS[user].roles[0]
            if request and role in request["waiting_for"]:
                refuse = stop == "refused" and user == "marcus"
                approval.decide(
                    session,
                    as_persona(user),
                    row["id"],
                    not refuse,
                    "Source of funds needs more detail" if refuse else None,
                )
        clock.advance(timedelta(minutes=rng.randint(5, 90)))
        if stop == "refused":
            break
    drain(CONSUMERS)
    with session_scope() as session:
        ready = transaction.get(session, row["id"])["state"] == State.APPROVED
        if not ready or stop == "approved":
            return
        transaction.instruct(session, row["id"], as_persona("tomas"))
    drain(CONSUMERS)
    clock.advance(timedelta(hours=rng.uniform(2, 30)))
    sponsor.answer()
    drain(CONSUMERS)


def reconcile(sponsor: LocalSponsor) -> None:
    with session_scope() as session:
        lines = [reconciliation.StatementRecord.model_validate(r) for r in sponsor.statement()]
        reconciliation.ingest(session, lines, "API")
        reconciliation.run(session)
    drain(CONSUMERS)


RISK = ("CONSERVATIVE", "MODERATE", "AGGRESSIVE")


def _likely(who: investor.InvestorProfile, fund: product.FundView, amount: D) -> bool:
    """Most synthetic orders should be sensible, so that history looks like a working desk."""
    return (
        who.accredited
        and (who.qualified_purchaser or not fund.requires_qualified_purchaser)
        and RISK.index(who.risk_class) >= RISK.index(fund.risk_level)
        and amount <= who.investable_assets * D("0.1")
    )


def _order(rng: random.Random, people: list, funds: list) -> tuple[investor.InvestorProfile, product.FundView, D]:
    """A sensible order most of the time, and now and then one that breaks a rule."""
    careless = rng.random() < 0.08
    while True:
        who, fund = rng.choice(people), rng.choice(funds)
        amount = D(fund.minimum_investment * rng.choice((1, 1, D("1.5"), 2, 3, 5)))
        if careless or _likely(who, fund, amount):
            return who, fund, amount


PORTFOLIO = [(17, "CSD1", 150000), (13, "NGP4", 200000), (8, "TRE5", 75000)]  # days ago, fund, commitment
OPEN_WORK: list[tuple[int, str | None, str]] = [  # hours ago, where it stops, how the sponsor behaves
    (110, None, "partial"),
    (98, None, "mismatch"),
    (90, None, "mismatch"),
    (46, "approved", "confirm"),
    (31, "approval", "confirm"),
    (29, "approved", "confirm"),
    (22, "approval", "confirm"),
    (5, "approval", "confirm"),
    (2, "approval", "confirm"),
]


def history(days: int = 75, seed: int = 7) -> None:
    rng, sponsor = random.Random(seed), LocalSponsor()
    use_sponsor(sponsor)
    with session_scope() as session:
        people = [p for p in investor.list_all(session) if p.legal_name not in ("Eleanor Whitfield", "Ravi Menon")]
        eleanor = investor.get(session, uuid.UUID(PERSONAS["eleanor"].investor_id))
        funds = [f for f in product.list_all(session) if f.window_open]
    outcomes: list[tuple[str | None, str]] = [(None, "confirm")] * 15 + [("refused", "confirm"), (None, "reject")]
    base = clock.now()
    try:
        with clock.shifted(-timedelta(days=days)):
            for day in range(days - 5):
                start = base - timedelta(days=days - day)
                if start.weekday() > 4:
                    continue
                for _ in range(rng.choice((1, 2, 2, 3))):
                    clock.advance(start + timedelta(minutes=rng.randint(0, 200)) - clock.now())
                    who, fund, amount = _order(rng, people, funds)
                    stop, mode = rng.choice(outcomes)
                    _walk(sponsor, who, fund, amount, stop, mode, rng)
                if day % 7 == 4:
                    reconcile(sponsor)
            for days_ago, code, size in PORTFOLIO:
                clock.advance(base - timedelta(days=days_ago) - clock.now())
                _walk(sponsor, eleanor, next(f for f in funds if f.code == code), D(size), None, "confirm", rng)
            for hours_ago, stop, mode in OPEN_WORK:
                clock.advance(base - timedelta(hours=hours_ago) - clock.now())
                while True:
                    who, fund, amount = _order(rng, people, funds)
                    if _likely(who, fund, amount):
                        break
                _walk(sponsor, who, fund, amount, stop, mode, rng)
            reconcile(sponsor)
            _calls_and_distributions(rng)
        _documents()
        _agreements()
        _sponsor_letters()
    finally:
        use_sponsor(None)


def _calls_and_distributions(rng: random.Random) -> None:
    with session_scope() as session:
        for row in position.list_all(session)[:6]:
            kind, user = ("CAPITAL_CALL", "tomas") if row["unfunded"] > 0 else ("DISTRIBUTION", "grace")
            size = row["unfunded"] * D("0.2") if kind == "CAPITAL_CALL" else row["funded"] * D("0.03")
            position.request_activity(session, as_persona(user), row["id"], kind, size.quantize(D("0.01")))
    drain(CONSUMERS)


AGREEMENT = """SYNTHETIC SUBSCRIPTION AGREEMENT (DEMONSTRATION ONLY)

Investor name: {name}
Account number: {account}
Fund name: Nettlemark Growth Partners IV
Commitment amount: $200,000.00
Tax ID: 000-00-1000
Accreditation basis: Net worth above $1 million, excluding the primary home
Signature: {name}
Signature date: {signed}
"""


def _agreements() -> None:
    """One complete agreement, and one with gaps to investigate."""
    with session_scope() as session:
        people = {p.legal_name: p for p in investor.list_all(session)}
        for name, gaps in (("Eleanor Whitfield", False), ("Amara Osei", True)):
            who = people[name]
            text = AGREEMENT.format(
                name=name, account=who.accounts[0]["number"], signed=clock.today() - timedelta(days=14)
            )
            if gaps:
                text = text.replace("Net worth above $1 million, excluding the primary home", "________").replace(
                    f"Signature: {name}", "Signature: "
                )
            saved = document.upload(
                session,
                as_persona("priya"),
                kind="SUBSCRIPTION_AGREEMENT",
                title="Nettlemark IV subscription agreement",
                filename=f"agreement-{who.accounts[0]['number']}.txt",
                content=text.encode(),
                investor_id=who.id,
            )
            found = extract(text)
            found.pop("values")
            document.save_extraction(session, saved["id"], found)
            knowledge.add_private_document(session, document.latest_text(session, as_persona("priya"), saved["id"]))


LETTER = """SYNTHETIC SETTLEMENT CONFIRMATION (DEMONSTRATION ONLY)

Order {reference}, {day}

{reason}

Sponsor operations
"""
FEE = (
    "We received your subscription payment of ${due:,.2f}. A one-time administration fee of ${gap:,.2f} was taken from "
    "the\namount before units were issued, so our register shows ${shown:,.2f} for this order."
)
TYPING_ERROR = (
    "We received ${due:,.2f} and issued units for the full amount. Our statement line of ${shown:,.2f} was typed "
    "incorrectly\nand will be replaced. The usual $75.00 wire charge was waived for this closing."
)


def sponsor_letter(reason: str, reference: str, due: D, shown: D) -> str:
    told = reason.format(due=due, gap=due - shown, shown=shown)
    return LETTER.format(reference=reference, day=clock.today(), reason=told)


def _sponsor_letters() -> None:
    """Two breaks look the same in the records. Only the sponsor's letters tell a fee from a typing error."""
    with session_scope() as session:
        rows = [b for b in reconciliation.breaks(session) if b["type"] == "AMOUNT_MISMATCH" and b["status"] == "OPEN"]
        for b, reason in zip(rows, (FEE, TYPING_ERROR), strict=False):
            order = transaction.get(session, b["transaction_id"])
            document.upload(
                session,
                as_persona("priya"),
                kind="SETTLEMENT_CONFIRMATION",
                title=f"Sponsor confirmation for {order['reference']}",
                filename=f"confirmation-{order['reference']}.txt",
                content=sponsor_letter(reason, order["reference"], b["expected"], b["actual"]).encode(),
                investor_id=order["investor_id"],
                transaction_id=order["id"],
            )


def _documents() -> None:
    with session_scope() as session:
        for row in position.list_all(session)[:8]:
            year = clock.today().year - 1
            body = (
                f"SYNTHETIC SCHEDULE K-1 (DEMONSTRATION ONLY)\nTax year: {year}\nFund: {row['fund_name']}\n"
                f"Account: {row['investor_account']}\nOrdinary income: ${row['funded'] * D('0.021'):,.2f}\n"
                f"Net long-term capital gain: ${row['funded'] * D('0.034'):,.2f}\nDistributions: $0.00\n"
            )
            document.upload(
                session,
                as_persona("priya"),
                kind="K1",
                title=f"{row['fund_name']} K-1 {year}",
                filename=f"k1-{row['fund_code']}-{year}.txt",
                content=body.encode(),
                investor_id=row["investor_id"],
            )


def main() -> None:
    telemetry.setup("aitp-seed")
    logging.getLogger("aitp.messaging").setLevel("ERROR")
    with session_scope() as session:
        added = knowledge.load_library(session)
        done = bool(session.scalar(select(func.count()).select_from(product.Fund)))
    log.info("knowledge base ready", extra={"fields": {"passages": added}})
    if done:
        log.info("data is already present; nothing to do")
        return
    reference_data()
    history()
    with session_scope() as session:
        balance = ledger.trial_balance(session)
        log.info(
            "seeded",
            extra={
                "fields": {
                    "transactions": transaction.search(session)[1],
                    "messages": session.scalar(select(func.count(Outbox.id))),
                    "trial_balance_even": balance["balanced"],
                    "as_of": date.today(),
                }
            },
        )


if __name__ == "__main__":
    main()
