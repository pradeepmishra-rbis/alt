"""Chart of accounts. Investor cash is a liability: the platform holds it for the investor."""

from dataclasses import dataclass

BANK = "1000"
ADJUSTMENTS = "5900"


def available(investor_account: str) -> str:
    return f"2100.{investor_account}"


def reserved(investor_account: str) -> str:
    return f"2110.{investor_account}"


def payable(fund_code: str) -> str:
    return f"2200.{fund_code}"


def interests_held(fund_code: str) -> str:
    return f"9000.{fund_code}"


def interests_owed(investor_account: str) -> str:
    return f"9100.{investor_account}"


@dataclass(frozen=True)
class Kind:
    name: str
    category: str
    normal: str  # D or C
    floor_zero: bool


KINDS = {
    "1000": Kind("Cash at bank", "ASSET", "D", True),
    "2100": Kind("Investor cash, available", "LIABILITY", "C", True),
    "2110": Kind("Investor cash, reserved", "LIABILITY", "C", True),
    "2200": Kind("Payable to sponsor", "LIABILITY", "C", True),
    "5900": Kind("Reconciliation adjustments", "EXPENSE", "D", False),
    "9000": Kind("Fund interests held", "MEMO", "D", True),
    "9100": Kind("Fund interests owed to investors", "MEMO", "C", True),
}


def describe(code: str) -> tuple[Kind, str | None]:
    head, _, owner = code.partition(".")
    kind = KINDS.get(head)
    if kind is None or bool(owner) != (head not in (BANK, ADJUSTMENTS)):
        raise ValueError(f"Unknown ledger account {code}")
    return kind, owner or None
