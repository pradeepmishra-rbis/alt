"""Outbox relay, inbox duplicate check, retries and dead letters.

Delivery is at least once. The inbox row, the handler's changes and any new outbox rows commit in
one transaction, so a crash at any point either leaves nothing or leaves a completed, recorded step.
"""

import logging
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from opentelemetry import trace
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from aitp.config import get_settings
from aitp.platform import clock
from aitp.platform.db import session_scope
from aitp.platform.events import Envelope, ProcessingFailed, emit
from aitp.platform.models import Alert, DeadLetter, Inbox, Outbox
from aitp.platform.telemetry import EVENT_LAG, EVENT_SECONDS, EVENTS, context_from, correlation_id, tracer

log = logging.getLogger("aitp.messaging")
Handler = Callable[[Session, Envelope], None]


@dataclass
class Consumer:
    name: str
    role: str = "app"
    handlers: dict[str, Handler] = field(default_factory=dict)

    def on(self, *event_types: str):
        def register(fn: Handler) -> Handler:
            for event_type in event_types:
                self.handlers[event_type] = fn
            return fn

        return register


def handle_once(consumer: Consumer, envelope: Envelope) -> str:
    """One attempt. Returns "processed" or "duplicate"; raises if the handler fails."""
    with session_scope(consumer.role) as session:
        # RETURNING, not rowcount: the driver may report an unknown count, which would look like success.
        first = session.scalar(
            insert(Inbox)
            .values(
                consumer=consumer.name,
                event_id=envelope.event_id,
                event_type=envelope.event_type,
                transaction_id=envelope.transaction_id,
                processed_at=clock.now(),
                duplicates_ignored=0,
            )
            .on_conflict_do_nothing()
            .returning(Inbox.event_id)
        )
        if first is None:
            session.execute(
                update(Inbox)
                .where(Inbox.consumer == consumer.name, Inbox.event_id == envelope.event_id)
                .values(duplicates_ignored=Inbox.duplicates_ignored + 1, last_duplicate_at=clock.now())
            )
            return "duplicate"
        consumer.handlers[envelope.event_type](session, envelope)
        return "processed"


def deliver(consumer: Consumer, envelope: Envelope) -> str:
    """Handle with retries. A message that keeps failing is stored as a dead letter, never dropped."""
    if envelope.event_type not in consumer.handlers:
        return "ignored"
    settings = get_settings()
    token = correlation_id.set(envelope.correlation_id)
    fields = {"consumer": consumer.name, "event_type": envelope.event_type, "event_id": envelope.event_id}
    try:
        with (
            tracer.start_as_current_span(
                f"{consumer.name} {envelope.event_type}",
                context=context_from(envelope.headers),
                kind=trace.SpanKind.CONSUMER,
                attributes={"aitp.transaction_id": str(envelope.transaction_id or "")},
            ),
            EVENT_SECONDS.labels(consumer.name).time(),
        ):
            EVENT_LAG.labels(consumer.name).observe(max(0, (clock.now() - envelope.occurred_at).total_seconds()))
            for attempt in range(1, settings.consumer_max_attempts + 1):
                try:
                    outcome = handle_once(consumer, envelope)
                    break
                except Exception as error:  # noqa: BLE001
                    log.warning("attempt failed", extra={"fields": {**fields, "attempt": attempt, "why": str(error)}})
                    if attempt == settings.consumer_max_attempts:
                        _bury(consumer, envelope, error, attempt)
                        outcome = "dead_letter"
                        break
                    time.sleep(settings.consumer_backoff_seconds * 2 ** (attempt - 1))
            EVENTS.labels(consumer.name, envelope.event_type, outcome).inc()
            log.info("message handled", extra={"fields": {**fields, "outcome": outcome}})
            return outcome
    finally:
        correlation_id.reset(token)


def _bury(consumer: Consumer, envelope: Envelope, error: Exception, attempts: int) -> None:
    with session_scope() as session:
        letter = DeadLetter(
            consumer=consumer.name,
            event_id=envelope.event_id,
            event_type=envelope.event_type,
            transaction_id=envelope.transaction_id,
            envelope=envelope.model_dump(mode="json"),
            error=f"{type(error).__name__}: {error}"[:2000],
            attempts=attempts,
            failed_at=clock.now(),
        )
        session.add(letter)
        session.add(
            Alert(
                severity="high",
                category="dead_letter",
                transaction_id=envelope.transaction_id,
                raised_at=clock.now(),
                message=f"{envelope.event_type} could not be handled by {consumer.name} after {attempts} attempts.",
            )
        )
        if envelope.transaction_id and envelope.event_type != "ProcessingFailed":
            emit(
                session,
                "ProcessingFailed",
                ProcessingFailed(consumer=consumer.name, failed_type=envelope.event_type, error=str(error)[:500]),
                aggregate_id=envelope.aggregate_id,
                cause=envelope,
            )


def publish_batch(send: Callable[[Envelope], None], flush: Callable[[], None] = lambda: None, limit: int = 200) -> int:
    """Send unpublished outbox rows in order. A crash before the commit sends them again, which is safe."""
    with session_scope() as session:
        rows = list(
            session.scalars(
                select(Outbox)
                .where(Outbox.published_at.is_(None))
                .order_by(Outbox.id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )
        for row in rows:
            send(Envelope.model_validate(row.envelope))
        flush()
        for row in rows:
            row.published_at = clock.now()
        return len(rows)


def drain(consumers: Iterable[Consumer], max_rounds: int = 200) -> int:
    """Run the workflow in this process, without a broker. Used by tests and seeding."""
    consumers = list(consumers)
    total = 0
    for _ in range(max_rounds):
        batch: list[Envelope] = []
        if not publish_batch(batch.append):
            return total
        for envelope in batch:
            for consumer in consumers:
                deliver(consumer, envelope)
        total += len(batch)
    raise RuntimeError("messages did not settle")


def replay_dead_letter(session: Session, letter_id: uuid.UUID, actor: str) -> DeadLetter:
    from aitp.platform.errors import NotFound

    letter = session.get(DeadLetter, letter_id, with_for_update=True)
    if letter is None:
        raise NotFound("No such dead letter")
    letter.replayed_at, letter.replayed_by = clock.now(), actor
    requeue(session, letter.event_id)
    return letter


def requeue(session: Session, event_id: uuid.UUID) -> None:
    """Send an already published message again under the same event ID."""
    session.execute(update(Outbox).where(Outbox.event_id == event_id).values(published_at=None))
