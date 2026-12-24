"""Matching rules as plain functions, so they can be tested without a database."""

from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class Internal:
    transaction: Decimal
    ledger: Decimal | None
    position: Decimal | None


@dataclass(frozen=True)
class Verdict:
    outcome: str  # MATCHED, MATCHED_IN_TOLERANCE, IN_TRANSIT, BREAK
    breaks: list[tuple[str, Decimal | None, Decimal | None, str]] = field(default_factory=list)


def compare(ours: Internal, sponsor: list[Decimal], bank: list[Decimal], tolerance: Decimal, late: bool) -> Verdict:
    """Compare the five views of one settled transaction. Each break is (type, expected, actual, detail)."""
    found: list[tuple[str, Decimal | None, Decimal | None, str]] = []
    expected = ours.transaction
    if ours.ledger != expected:
        found.append(("LEDGER_MISMATCH", expected, ours.ledger, "The ledger amount differs from the transaction."))
    if ours.position != expected:
        found.append(("POSITION_MISMATCH", expected, ours.position, "The position activity differs."))
    exact = True
    for name, amounts in (("Sponsor", sponsor), ("Bank", bank)):
        if not amounts:
            exact = False
            if late:
                found.append(("MISSING_EXTERNAL", expected, None, f"{name} statement has no matching record."))
            continue
        if len(amounts) > 1:
            found.append(
                (
                    "DUPLICATE_EXTERNAL",
                    expected,
                    sum(amounts, Decimal(0)),
                    f"{name} statement lists this transaction {len(amounts)} times.",
                )
            )
            continue
        gap = abs(amounts[0] - expected)
        if gap > tolerance:
            found.append(("AMOUNT_MISMATCH", expected, amounts[0], f"{name} reports a different amount."))
        exact = exact and gap == 0
    if found:
        return Verdict("BREAK", found)
    if not sponsor or not bank:
        return Verdict("IN_TRANSIT")
    return Verdict("MATCHED" if exact else "MATCHED_IN_TOLERANCE")
