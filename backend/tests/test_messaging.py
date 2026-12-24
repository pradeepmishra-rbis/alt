from decimal import Decimal as D

import pytest
from sqlalchemy import select

from aitp.contexts.ledger import service as ledger
from aitp.contexts.transaction import service as transaction
from aitp.platform.db import session_scope
from aitp.platform.errors import Conflict
from aitp.platform.events import Envelope, LedgerPosted, emit
from aitp.platform.idempotency import once
from aitp.platform.messaging import Consumer, deliver, drain, publish_batch, replay_dead_letter, requeue
from aitp.platform.models import DeadLetter, Inbox, Outbox
from aitp.workflow import CONSUMERS


def event_of(tid, event_type):
    with session_scope() as s:
        return s.scalars(select(Outbox).where(Outbox.transaction_id == tid, Outbox.event_type == event_type)
                         .order_by(Outbox.id)).all()


def test_same_settlement_event_twice_posts_once(flow):
    tid = flow.settled(flow.new_investor())
    before = flow.purposes(tid)
    [event] = event_of(tid, "SettlementConfirmed")
    with session_scope() as s:
        requeue(s, event.event_id)
    flow.run()
    assert flow.purposes(tid) == before
    with session_scope() as s:
        seen = s.get(Inbox, ("transaction", event.event_id))
        assert seen.duplicates_ignored == 1


def test_sponsor_answering_twice_posts_once(flow):
    """Two callbacks become two different events, so the inbox alone would not catch them."""
    tid = flow.settled(flow.new_investor(), mode="duplicate")
    assert len(event_of(tid, "SettlementConfirmed")) == 2
    assert flow.purposes(tid) == ["INSTRUCT", "RECORD_INTEREST", "RESERVE", "SETTLE_CASH"]


def test_replaying_every_message_changes_nothing(flow):
    who = flow.new_investor()
    tid = flow.settled(who)
    flow.reconcile()
    before = (flow.purposes(tid), flow.cash(who), flow.get(tid)["state"])
    with session_scope() as s:
        for row in s.scalars(select(Outbox).where(Outbox.transaction_id == tid)):
            row.published_at = None
    flow.run()
    assert (flow.purposes(tid), flow.cash(who), flow.get(tid)["state"]) == before


def test_messages_reordered_and_resent_as_new_events(flow):
    tid = flow.settled(flow.new_investor())
    before = flow.purposes(tid)
    with session_scope() as s:
        for row in s.scalars(select(Outbox).where(Outbox.transaction_id == tid).order_by(Outbox.id.desc())).all():
            old = Envelope.model_validate(row.envelope)
            emit(s, old.event_type, old.typed(), aggregate_id=old.aggregate_id, transaction_id=tid)
    flow.run()
    assert flow.purposes(tid) == before
    assert flow.get(tid)["state"] == "RECONCILIATION_PENDING"


def _outbox_event():
    with session_scope() as s:
        emit(s, "LedgerPosted", LedgerPosted(reference="x", purposes=[], journal_ids=[]), aggregate_id="x")
    out = []
    publish_batch(out.append)
    return out[-1]


def test_failed_handler_leaves_nothing_behind_and_becomes_a_dead_letter():
    calls = []
    broken = Consumer("broken-test")

    @broken.on("LedgerPosted")
    def fail(session, event):
        calls.append(1)
        emit(session, "LedgerPosted", event.typed(), aggregate_id="ghost")
        raise RuntimeError("boom")

    event = _outbox_event()
    assert deliver(broken, event) == "dead_letter"
    assert len(calls) == 3
    with session_scope() as s:
        assert s.get(Inbox, ("broken-test", event.event_id)) is None
        assert not s.scalar(select(Outbox).where(Outbox.envelope["aggregate_id"].astext == "ghost"))
        letter = s.scalar(select(DeadLetter).where(DeadLetter.event_id == event.event_id))
        assert "boom" in letter.error
        replay_dead_letter(s, letter.id, "marcus")
    broken.handlers["LedgerPosted"] = lambda s, e: None
    drain([broken])
    with session_scope() as s:
        assert s.get(Inbox, ("broken-test", event.event_id)) is not None


def test_crash_after_commit_is_harmless(flow):
    """The process dies after the database commit and before the broker hears about it."""
    tid = flow.submit(flow.new_investor())
    out = []
    with session_scope() as s:
        for row in s.scalars(select(Outbox).where(Outbox.transaction_id == tid)):
            out.append(Envelope.model_validate(row.envelope))
    for event in out:
        for consumer in CONSUMERS:
            assert deliver(consumer, event) in ("duplicate", "ignored")
    assert flow.purposes(tid) == ["RESERVE"]


def test_nothing_is_sent_when_the_transaction_rolls_back(flow):
    tid = flow.draft(flow.new_investor())
    with pytest.raises(RuntimeError), session_scope() as s:
        from aitp.seed import as_persona

        transaction.submit(s, tid, as_persona("priya"))
        raise RuntimeError("later failure")
    assert flow.run() == 0
    assert flow.get(tid)["state"] == "DRAFT"


def test_api_idempotency_key():
    runs = []

    def action():
        runs.append(1)
        return {"n": len(runs), "amount": D("1.50")}

    for _ in range(2):
        with session_scope() as s:
            assert once(s, "u", "k1", {"a": 1}, action)["n"] == 1
    with session_scope() as s, pytest.raises(Conflict):
        once(s, "u", "k1", {"a": 2}, action)
    assert len(runs) == 1


def test_ledger_accepts_a_resent_command(flow):
    tid = flow.submit(flow.new_investor())
    [cmd] = event_of(tid, "PostJournals")
    with session_scope() as s:
        old = Envelope.model_validate(cmd.envelope)
        emit(s, "PostJournals", old.typed(), aggregate_id=old.aggregate_id, transaction_id=tid)
    flow.run()
    replies = event_of(tid, "LedgerPosted")
    assert [r.envelope["payload"]["already_posted"] for r in replies] == [False, True]
    with session_scope() as s:
        assert ledger.journal_count(s, str(tid)) == 1
