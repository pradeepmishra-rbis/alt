"""The only definition of what a transaction may do. The database holds a copy and enforces it too."""

import enum
from dataclasses import dataclass

from aitp.platform.security import Role


class State(enum.StrEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    ELIGIBILITY_PENDING = "ELIGIBILITY_PENDING"
    ELIGIBILITY_APPROVED = "ELIGIBILITY_APPROVED"
    ELIGIBILITY_REJECTED = "ELIGIBILITY_REJECTED"
    FUNDING_PENDING = "FUNDING_PENDING"
    FUNDING_RESERVED = "FUNDING_RESERVED"
    APPROVAL_PENDING = "APPROVAL_PENDING"
    APPROVED = "APPROVED"
    SETTLEMENT_PENDING = "SETTLEMENT_PENDING"
    SETTLED = "SETTLED"
    RECONCILIATION_PENDING = "RECONCILIATION_PENDING"
    RECONCILED = "RECONCILED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    EXCEPTION = "EXCEPTION"


S = State
TERMINAL = frozenset({S.RECONCILED, S.REJECTED, S.CANCELLED, S.FAILED})
SYSTEM_ONLY: frozenset[Role] = frozenset()
_makers = frozenset({Role.INVESTOR, Role.OPS_ANALYST})


@dataclass(frozen=True)
class Transition:
    source: State
    target: State
    trigger: str
    roles: frozenset[Role] = SYSTEM_ONLY  # who may ask; empty means only the workflow engine
    system: bool = True  # whether the engine may also do it, for example on a timer
    origins: frozenset[State] = frozenset()  # for EXCEPTION: where the transaction must have come from


def _t(source, target, trigger, roles=SYSTEM_ONLY, system=True, origins=()):
    return Transition(source, target, trigger, frozenset(roles), system, frozenset(origins))


TRANSITIONS: tuple[Transition, ...] = (
    _t(S.DRAFT, S.SUBMITTED, "submit", _makers, system=False),
    _t(S.DRAFT, S.CANCELLED, "cancel", _makers),
    _t(S.SUBMITTED, S.ELIGIBILITY_PENDING, "start_checks"),
    _t(S.ELIGIBILITY_PENDING, S.ELIGIBILITY_APPROVED, "eligibility_passed"),
    _t(S.ELIGIBILITY_PENDING, S.ELIGIBILITY_REJECTED, "eligibility_failed"),
    _t(S.ELIGIBILITY_REJECTED, S.ELIGIBILITY_PENDING, "re_evaluate", {Role.OPS_ANALYST}, system=False),
    _t(S.ELIGIBILITY_REJECTED, S.REJECTED, "close", {Role.OPS_ANALYST}),
    _t(S.ELIGIBILITY_APPROVED, S.FUNDING_PENDING, "request_funds"),
    _t(S.FUNDING_PENDING, S.FUNDING_RESERVED, "funds_reserved"),
    _t(S.FUNDING_RESERVED, S.APPROVAL_PENDING, "route_approval"),
    _t(S.APPROVAL_PENDING, S.APPROVED, "approve"),
    _t(S.APPROVAL_PENDING, S.REJECTED, "reject"),
    _t(S.APPROVAL_PENDING, S.CANCELLED, "cancel", _makers),
    _t(S.APPROVED, S.SETTLEMENT_PENDING, "instruct", {Role.SETTLEMENT}, system=False),
    _t(S.APPROVED, S.CANCELLED, "cancel", _makers),
    _t(S.SETTLEMENT_PENDING, S.SETTLED, "settled"),
    _t(S.SETTLEMENT_PENDING, S.FAILED, "sponsor_rejected"),
    _t(S.SETTLED, S.RECONCILIATION_PENDING, "queue_reconciliation"),
    _t(S.RECONCILIATION_PENDING, S.RECONCILED, "matched"),
    _t(S.ELIGIBILITY_PENDING, S.EXCEPTION, "raise_exception"),
    _t(S.FUNDING_PENDING, S.EXCEPTION, "raise_exception"),
    _t(S.APPROVED, S.EXCEPTION, "raise_exception"),
    _t(S.SETTLEMENT_PENDING, S.EXCEPTION, "raise_exception"),
    _t(S.RECONCILIATION_PENDING, S.EXCEPTION, "raise_exception"),
    *(
        _t(S.EXCEPTION, origin, "retry", {Role.OPS_MANAGER}, system=False, origins={origin})
        for origin in (
            S.ELIGIBILITY_PENDING,
            S.FUNDING_PENDING,
            S.APPROVED,
            S.SETTLEMENT_PENDING,
            S.RECONCILIATION_PENDING,
        )
    ),
    _t(S.EXCEPTION, S.SETTLED, "partial_settled", origins={S.SETTLEMENT_PENDING}),
    _t(S.EXCEPTION, S.RECONCILED, "break_resolved", origins={S.RECONCILIATION_PENDING}),
    _t(
        S.EXCEPTION,
        S.FAILED,
        "abandon",
        {Role.OPS_MANAGER},
        origins={S.ELIGIBILITY_PENDING, S.FUNDING_PENDING, S.APPROVED, S.SETTLEMENT_PENDING},
    ),
)


def find(source: State, trigger: str, origin: State | None = None) -> Transition | None:
    for t in TRANSITIONS:
        if t.source == source and t.trigger == trigger and (not t.origins or origin in t.origins):
            return t
    return None


def pairs() -> set[tuple[str, str]]:
    return {(t.source.value, t.target.value) for t in TRANSITIONS}
