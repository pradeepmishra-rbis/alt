"""Eligibility rules. Plain functions of their inputs: no database, no clock, no language model.

Limits are demonstration defaults. They follow the shape of US private-fund rules but are not legal advice.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal

RULE_SET = "2026.1"
RISK_ORDER = {"CONSERVATIVE": 1, "MODERATE": 2, "AGGRESSIVE": 3}
MAX_SINGLE_FUND = Decimal("0.25")
MAX_ALTERNATIVES = Decimal("0.50")
REQUIRED_DOCUMENTS = ("ACCREDITATION_LETTER", "TAX_FORM")


@dataclass(frozen=True)
class Facts:
    as_of: date
    commitment: Decimal
    kyc_status: str
    accredited: bool
    accreditation_expires: date | None
    qualified_purchaser: bool
    risk_class: str
    investable_assets: Decimal
    documents: tuple[str, ...]
    account_status: str
    agreement_signed: bool
    fund_status: str
    window_opens: date
    window_closes: date
    minimum: Decimal
    needs_qualified_purchaser: bool
    fund_risk: str
    committed_to_fund: Decimal
    committed_to_alternatives: Decimal


@dataclass(frozen=True)
class Result:
    rule: str
    title: str
    passed: bool
    explanation: str


def _share(part: Decimal, whole: Decimal) -> Decimal:
    return part / whole if whole > 0 else Decimal(999)


def _kyc(f: Facts):
    return f.kyc_status == "VERIFIED", f"Simulated identity check is {f.kyc_status.lower()}."


def _account(f: Facts):
    return f.account_status == "ACTIVE", f"Account is {f.account_status.lower()}."


def _accredited(f: Facts):
    if not f.accredited:
        return False, "The investor is not recorded as accredited."
    if f.accreditation_expires and f.accreditation_expires < f.as_of:
        return False, f"Accreditation expired on {f.accreditation_expires}."
    return True, "Accreditation is current."


def _qualified(f: Facts):
    if not f.needs_qualified_purchaser:
        return True, "This fund does not require a qualified purchaser."
    return f.qualified_purchaser, (
        "Qualified purchaser status is recorded."
        if f.qualified_purchaser
        else "This fund is limited to qualified purchasers and the investor is not recorded as one."
    )


def _window(f: Facts):
    inside = f.fund_status == "OPEN" and f.window_opens <= f.as_of <= f.window_closes
    return inside, f"Fund is {f.fund_status.lower()}; window runs {f.window_opens} to {f.window_closes}."


def _minimum(f: Facts):
    return f.commitment >= f.minimum, f"Commitment ${f.commitment:,.2f}; fund minimum ${f.minimum:,.2f}."


def _risk(f: Facts):
    fits = RISK_ORDER[f.risk_class] >= RISK_ORDER[f.fund_risk]
    return fits, f"Investor profile is {f.risk_class.lower()}; fund risk is {f.fund_risk.lower()}."


def _fund_share(f: Facts):
    share = _share(f.committed_to_fund + f.commitment, f.investable_assets)
    return share <= MAX_SINGLE_FUND, f"{share:.1%} of investable assets in this fund; limit {MAX_SINGLE_FUND:.0%}."


def _alternatives_share(f: Facts):
    share = _share(f.committed_to_alternatives + f.commitment, f.investable_assets)
    return share <= MAX_ALTERNATIVES, f"{share:.1%} of investable assets in alternatives; limit {MAX_ALTERNATIVES:.0%}."


def _documents(f: Facts):
    missing = [d for d in REQUIRED_DOCUMENTS if d not in f.documents]
    if not f.agreement_signed:
        missing.append("SUBSCRIPTION_AGREEMENT")
    names = ", ".join(m.replace("_", " ").lower() for m in missing)
    return not missing, f"Missing: {names}." if missing else "All required documents are on file."


RULES: tuple[tuple[str, str, Callable[[Facts], tuple[bool, str]]], ...] = (
    ("ELG-01", "Identity verified", _kyc),
    ("ELG-02", "Account unrestricted", _account),
    ("ELG-03", "Accredited investor", _accredited),
    ("ELG-04", "Qualified purchaser", _qualified),
    ("ELG-05", "Subscription window", _window),
    ("ELG-06", "Minimum investment", _minimum),
    ("ELG-07", "Risk suitability", _risk),
    ("ELG-08", "Single-fund concentration", _fund_share),
    ("ELG-09", "Alternatives concentration", _alternatives_share),
    ("ELG-10", "Required documents", _documents),
)


def evaluate(facts: Facts) -> list[Result]:
    results = []
    for code, title, check in RULES:
        passed, explanation = check(facts)
        results.append(Result(code, title, bool(passed), explanation))
    return results


def snapshot(facts: Facts) -> dict:
    return {k: (list(v) if isinstance(v, tuple) else str(v)) for k, v in asdict(facts).items()}
