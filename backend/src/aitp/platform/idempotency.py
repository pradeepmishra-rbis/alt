import hashlib
import json
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from aitp.platform import clock
from aitp.platform.errors import Conflict, DomainError
from aitp.platform.models import IdempotencyRecord


def once(session: Session, principal: str, key: str | None, body: dict, action: Callable[[], dict]) -> dict:
    """Run an API action at most once per key. The same key with a different body is refused."""
    if not key or len(key) > 120:
        raise DomainError("Send an Idempotency-Key header", code="idempotency_key_required")
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"idem:{principal}:{key}"}
    )
    saved = session.get(IdempotencyRecord, (principal, key))
    if saved:
        if saved.request_hash != digest:
            raise Conflict("This idempotency key was used for a different request", code="idempotency_key_reused")
        return saved.response
    response = json.loads(json.dumps(action(), default=str))
    session.add(
        IdempotencyRecord(principal=principal, key=key, request_hash=digest, response=response, created_at=clock.now())
    )
    return response
