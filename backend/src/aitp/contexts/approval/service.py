"""Published interface of Approval Management: tiers, maker-checker and delegation."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from aitp.config import get_settings
from aitp.contexts.approval.models import ApprovalDecision, ApprovalRequest, Delegation
from aitp.platform import audit, clock
from aitp.platform.errors import Conflict, DomainError, Forbidden
from aitp.platform.events import ApprovalOutcome, ApprovalRequested, Envelope, RequestApproval, emit
from aitp.platform.messaging import Consumer
from aitp.platform.security import Principal, Role

consumer = Consumer("approval")
APPROVER_ROLES = (Role.OPS_MANAGER, Role.COMPLIANCE, Role.CONTROLLER)


def required_roles(amount: Decimal) -> list[str]:
    settings = get_settings()
    roles = [Role.OPS_MANAGER.value]
    if amount >= settings.tier2_threshold:
        roles.append(Role.COMPLIANCE.value)
    if amount >= settings.tier3_threshold:
        roles.append(Role.CONTROLLER.value)
    return roles


@consumer.on("RequestApproval")
def open_request(session: Session, event: Envelope) -> None:
    command: RequestApproval = event.typed()
    assert event.transaction_id
    if session.scalar(select(ApprovalRequest).where(ApprovalRequest.transaction_id == event.transaction_id)):
        return
    row = ApprovalRequest(
        id=uuid.uuid4(),
        transaction_id=event.transaction_id,
        amount=command.amount,
        makers=command.makers,
        required_roles=required_roles(command.amount),
        status="OPEN",
        created_at=clock.now(),
    )
    session.add(row)
    emit(
        session,
        "ApprovalRequested",
        ApprovalRequested(request_id=row.id, required_roles=row.required_roles),
        aggregate_id=row.id,
        cause=event,
    )


def _outstanding(row: ApprovalRequest) -> list[str]:
    done = {d.role for d in row.decisions if d.approved}
    return [r for r in row.required_roles if r not in done]


def _delegated(session: Session, user: str) -> list[Delegation]:
    today = clock.today()
    return list(
        session.scalars(
            select(Delegation).where(Delegation.to_user == user, Delegation.starts <= today, Delegation.ends >= today)
        )
    )


def decide(
    session: Session, actor: Principal, transaction_id: uuid.UUID, approve: bool, reason: str | None
) -> ApprovalRequest:
    row = session.scalar(
        select(ApprovalRequest).where(ApprovalRequest.transaction_id == transaction_id).with_for_update()
    )
    if row is None:
        # The request is opened by a message, so it can arrive just after the state changes.
        raise Conflict("Approval has not been requested yet. Try again in a moment", code="approval_not_requested")
    if row.status != "OPEN":
        raise Conflict("This request was already decided")
    if not approve and not (reason or "").strip():
        raise DomainError("Give a reason for the rejection", code="reason_required")
    if actor.subject in row.makers:
        raise Forbidden("You prepared this transaction, so someone else must approve it", code="segregation_of_duties")
    if any(d.decided_by == actor.subject for d in row.decisions):
        raise Forbidden("Each approval must come from a different person", code="segregation_of_duties")
    role, behalf = _acting_role(session, actor, row)
    actor.require_recent_code()

    row.decisions.append(
        ApprovalDecision(
            role=role,
            decided_by=actor.subject,
            decided_by_name=actor.name,
            on_behalf_of=behalf,
            approved=approve,
            reason=reason,
            at=clock.now(),
        )
    )
    audit.record(
        session,
        f"transaction:{transaction_id}",
        actor.subject,
        role,
        "approval.given" if approve else "approval.refused",
        reason=reason,
        on_behalf_of=behalf,
    )
    if not approve:
        row.status = "REJECTED"
    elif not _outstanding(row):
        row.status = "APPROVED"
    if row.status != "OPEN":
        emit(
            session,
            "TransactionApproved" if approve else "TransactionRejected",
            ApprovalOutcome(request_id=row.id, decided_by=actor.subject, reason=reason),
            aggregate_id=row.id,
            transaction_id=transaction_id,
        )
    session.flush()
    return row


def _acting_role(session: Session, actor: Principal, row: ApprovalRequest) -> tuple[str, str | None]:
    waiting = _outstanding(row)
    for role in waiting:
        if role in actor.roles:
            return role, None
    for d in _delegated(session, actor.subject):
        if d.role in waiting:
            if d.from_user in row.makers:
                raise Forbidden("The delegating person prepared this transaction", code="segregation_of_duties")
            return d.role, d.from_user
    raise Forbidden("This approval needs a different role", needed=waiting)


def withdraw(session: Session, transaction_id: uuid.UUID) -> None:
    row = session.scalar(
        select(ApprovalRequest).where(ApprovalRequest.transaction_id == transaction_id).with_for_update()
    )
    if row and row.status == "OPEN":
        row.status = "WITHDRAWN"


def is_fully_approved(session: Session, transaction_id: uuid.UUID) -> bool:
    row = session.scalar(select(ApprovalRequest).where(ApprovalRequest.transaction_id == transaction_id))
    return bool(row and row.status == "APPROVED" and not _outstanding(row))


def get(session: Session, transaction_id: uuid.UUID) -> dict | None:
    row = session.scalar(select(ApprovalRequest).where(ApprovalRequest.transaction_id == transaction_id))
    if row is None:
        return None
    return {
        "status": row.status,
        "required_roles": row.required_roles,
        "waiting_for": _outstanding(row),
        "created_at": row.created_at,
        "decisions": [
            {
                k: getattr(d, k)
                for k in ("role", "decided_by", "decided_by_name", "on_behalf_of", "approved", "reason", "at")
            }
            for d in row.decisions
        ],
    }


def delegate(session: Session, actor: Principal, role: str, to_user: str, starts: date, ends: date) -> Delegation:
    if role not in APPROVER_ROLES or role not in actor.roles:
        raise Forbidden("You can delegate only an approval role that you hold")
    if to_user == actor.subject or ends < starts or (ends - starts).days > 30:
        raise DomainError("Delegate to someone else, for at most 30 days")
    row = Delegation(role=role, from_user=actor.subject, to_user=to_user, starts=starts, ends=ends)
    session.add(row)
    audit.record(
        session,
        f"user:{actor.subject}",
        actor.subject,
        actor.role,
        "approval.delegated",
        delegated_role=role,
        to=to_user,
        starts=starts,
        ends=ends,
    )
    session.flush()
    return row
