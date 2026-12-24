import hashlib
import json

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from aitp.platform import clock
from aitp.platform.models import AuditRecord
from aitp.platform.telemetry import correlation_id

GENESIS = "0" * 64


def _digest(prev: str, record: dict) -> str:
    return hashlib.sha256((prev + json.dumps(record, sort_keys=True, default=str)).encode()).hexdigest()


def _body(r: AuditRecord) -> dict:
    return {
        "stream": r.stream,
        "seq": r.seq,
        "at": r.at.isoformat(),
        "actor": r.actor,
        "role": r.role,
        "action": r.action,
        "detail": r.detail,
        "correlation_id": r.correlation_id,
    }


def record(session: Session, stream: str, actor: str, role: str, action: str, /, **detail) -> None:
    """Write in the caller's transaction, so the audit row and the change commit together."""
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:s, 0))"), {"s": f"audit:{stream}"})
    last = session.scalar(
        select(AuditRecord).where(AuditRecord.stream == stream).order_by(AuditRecord.seq.desc()).limit(1)
    )
    row = AuditRecord(
        stream=stream,
        seq=(last.seq + 1 if last else 1),
        at=clock.now(),
        actor=actor,
        role=role,
        action=action,
        detail=json.loads(json.dumps(detail, default=str)),
        correlation_id=correlation_id.get(),
        prev_hash=last.hash if last else GENESIS,
    )
    row.hash = _digest(row.prev_hash, _body(row))
    session.add(row)
    session.flush()


def history(session: Session, stream: str) -> list[AuditRecord]:
    return list(session.scalars(select(AuditRecord).where(AuditRecord.stream == stream).order_by(AuditRecord.seq)))


def verify(session: Session, stream: str) -> bool:
    prev = GENESIS
    for number, row in enumerate(history(session, stream), start=1):
        if row.seq != number or row.prev_hash != prev or row.hash != _digest(prev, _body(row)):
            return False
        prev = row.hash
    return True
