import contextlib
import uuid
from decimal import Decimal as D

import psycopg
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from aitp.contexts.ledger import accounts as chart
from aitp.contexts.ledger import service as ledger
from aitp.platform import clock
from aitp.platform.db import session_scope
from aitp.platform.errors import Conflict, DomainError, Forbidden
from aitp.platform.events import JournalSpec, Line, PostJournals
from aitp.platform.messaging import drain
from aitp.seed import as_persona
from aitp.workflow import CONSUMERS


def command(reference, *specs):
    return PostJournals(reference=reference, journals=list(specs), effective_date=clock.today())


def spec(purpose, debit, credit, amount):
    return JournalSpec(
        purpose=purpose,
        description="test",
        lines=[Line(account=debit, side="D", amount=D(amount)), Line(account=credit, side="C", amount=D(amount))],
    )


def post(cmd):
    with session_scope("ledger") as s:
        return ledger.post(s, cmd, uuid.uuid4(), "test")


def test_unbalanced_journal_is_refused():
    bad = JournalSpec(
        purpose="X",
        description="x",
        lines=[
            Line(account=chart.BANK, side="D", amount=D(10)),
            Line(account=chart.available("U1"), side="C", amount=D(9)),
        ],
    )
    with pytest.raises(DomainError):
        post(command("unbalanced", bad))


def test_database_refuses_an_unbalanced_journal_even_without_the_service(owner_db):
    jid = uuid.uuid4()
    with pytest.raises(psycopg.errors.CheckViolation):
        owner_db.execute("INSERT INTO ledger.account VALUES ('T1','t','ASSET','D',false,null,'USD',0,0,now())")
        owner_db.execute(
            "INSERT INTO ledger.journal (id,reference,purpose,description,currency,posting_date,effective_date,"
            "posted_at,content_hash,event_id,correlation_id) VALUES (%s,'raw','RAW','x','USD',now(),now(),now(),"
            "'h',%s,'c')",
            (jid, uuid.uuid4()),
        )
        owner_db.execute("INSERT INTO ledger.journal_line VALUES (%s,1,'T1','D',5),(%s,2,'T1','C',4)", (jid, jid))
        owner_db.commit()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE ledger.journal SET description = 'changed'",
        "DELETE FROM ledger.journal",
        "UPDATE ledger.journal_line SET amount = 1",
        "DELETE FROM ledger.journal_line",
        "TRUNCATE ledger.journal CASCADE",
        "UPDATE platform.audit SET actor = 'nobody'",
    ],
)
def test_posted_records_cannot_change_even_for_the_owner(owner_db, statement):
    post(command(f"imm-{uuid.uuid4()}", spec("DEPOSIT", chart.BANK, chart.available("IMM"), 5)))
    with session_scope() as s:
        from aitp.platform import audit

        audit.record(s, "test", "a", "b", "c")
    with pytest.raises(psycopg.errors.RestrictViolation):
        owner_db.execute(statement)


def test_workflow_role_cannot_write_journals():
    with pytest.raises(DBAPIError, match="permission denied"), session_scope() as s:
        s.execute(text("INSERT INTO ledger.journal_line VALUES (gen_random_uuid(), 1, '1000', 'D', 1)"))


def test_ledger_role_cannot_change_a_transaction():
    with pytest.raises(DBAPIError, match="permission denied"), session_scope("ledger") as s:
        s.execute(text("UPDATE txn.subscription SET state = 'SETTLED'"))


def test_same_request_under_a_new_event_id_posts_once():
    ref = f"dup-{uuid.uuid4()}"
    cmd = command(ref, spec("DEPOSIT", chart.BANK, chart.available("DUP"), 100))
    first, already = post(cmd)
    second, again = post(cmd)
    assert (already, again) == (False, True)
    assert first[0].id == second[0].id


def test_same_key_with_a_different_amount_is_refused():
    ref = f"key-{uuid.uuid4()}"
    post(command(ref, spec("DEPOSIT", chart.BANK, chart.available("KEY"), 100)))
    with pytest.raises(Conflict):
        post(command(ref, spec("DEPOSIT", chart.BANK, chart.available("KEY"), 101)))


def test_group_of_journals_posts_together_or_not_at_all():
    ref, acct = f"atomic-{uuid.uuid4()}", f"A{uuid.uuid4().hex[:6]}"
    with pytest.raises(ledger.Refused):
        post(
            command(
                ref,
                spec("ONE", chart.BANK, chart.available(acct), 10),
                spec("TWO", chart.available(acct), chart.reserved(acct), 11),
            )
        )
    with session_scope() as s:
        assert ledger.journal_count(s, ref) == 0
        assert ledger.available_cash(s, acct) == 0


def test_reversal_restores_balances_and_happens_once():
    ref, acct = f"rev-{uuid.uuid4()}", f"R{uuid.uuid4().hex[:6]}"
    post(command(ref, spec("DEPOSIT", chart.BANK, chart.available(acct), 70)))
    undo = JournalSpec(purpose="REVERSE_DEPOSIT", description="undo", reverses_purpose="DEPOSIT")
    post(command(ref, undo))
    post(command(ref, undo))
    with session_scope() as s:
        assert ledger.available_cash(s, acct) == 0
        assert ledger.journal_count(s, ref) == 2
        original = next(j for j in ledger.journals(s, reference=ref) if j["purpose"] == "DEPOSIT")
        assert original["reversed_by"]


def test_two_requests_racing_for_the_same_cash():
    from concurrent.futures import ThreadPoolExecutor

    acct = f"C{uuid.uuid4().hex[:6]}"
    post(command(f"race-{acct}", spec("DEPOSIT", chart.BANK, chart.available(acct), 100)))

    def reserve(n):
        try:
            post(command(f"race-{acct}-{n}", spec("RESERVE", chart.available(acct), chart.reserved(acct), 80)))
            return True
        except ledger.Refused:
            return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(reserve, range(8))) == 1
    with session_scope() as s:
        assert ledger.available_cash(s, acct) == 20


@settings(max_examples=40, deadline=None)
@given(
    st.lists(
        st.tuples(st.sampled_from(["in", "hold", "free"]), st.decimals("0.01", "9999.99", places=2)),
        min_size=1,
        max_size=8,
    )
)
def test_any_sequence_keeps_the_books_even(steps):
    acct = f"P{uuid.uuid4().hex[:8]}"
    a, r = chart.available(acct), chart.reserved(acct)
    pairs = {"in": (chart.BANK, a), "hold": (a, r), "free": (r, a)}
    for n, (kind, amount) in enumerate(steps):
        with contextlib.suppress(ledger.Refused):
            post(command(f"{acct}-{n}", spec("STEP", *pairs[kind], amount)))
    with session_scope() as s:
        cash = ledger.cash(s, acct)
        assert cash["available"] >= 0 and cash["reserved"] >= 0
        assert ledger.trial_balance(s)["balanced"]
        assert ledger.stored_balances_match_journals(s)


def test_manual_adjustment_needs_two_people(flow):
    who = flow.new_investor()
    lines = [
        Line(account=chart.BANK, side="D", amount=D(5)),
        Line(account=chart.available(who.accounts[0]["number"]), side="C", amount=D(5)),
    ]
    with session_scope() as s:
        request = ledger.request_adjustment(s, as_persona("priya"), reason="Rounding", lines=lines)
    with session_scope() as s, pytest.raises(Forbidden):
        ledger.decide_adjustment(s, as_persona("priya"), request.id, True)
    with session_scope() as s:
        ledger.decide_adjustment(s, as_persona("grace"), request.id, True)
    drain(CONSUMERS)
    assert flow.cash(who)[0] == D(1000005)
