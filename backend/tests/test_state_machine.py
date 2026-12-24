import itertools

import psycopg
import pytest

from aitp.contexts.transaction.state_machine import TERMINAL, TRANSITIONS, State, pairs


def reach(start, edges):
    seen, queue = {start}, [start]
    while queue:
        here = queue.pop()
        for a, b in edges:
            if a == here and b not in seen:
                seen.add(b)
                queue.append(b)
    return seen


def test_shape():
    edges = pairs()
    assert len(edges) == 32
    assert reach("DRAFT", edges) == {s.value for s in State}
    for state in State:
        assert (state in TERMINAL) == (not any(a == state for a, _ in edges))
        assert reach(state.value, edges) & {t.value for t in TERMINAL}


def test_only_reconciled_can_end_a_settled_transaction():
    edges = set()
    for t in TRANSITIONS:  # split EXCEPTION by where the transaction came from
        if t.target is State.EXCEPTION:
            edges.add((t.source.value, f"X_{t.source}"))
        elif t.source is State.EXCEPTION:
            edges |= {(f"X_{o}", t.target.value) for o in t.origins}
        else:
            edges.add((t.source.value, t.target.value))
    assert reach("SETTLED", edges) & {t.value for t in TERMINAL} == {"RECONCILED"}


def test_settlement_cannot_be_reached_without_approval():
    edges = {(a, b) for a, b in pairs() if "APPROVED" not in (a, b) and "EXCEPTION" not in (a, b)}
    assert "SETTLED" not in reach("DRAFT", edges)


def test_database_copy_matches_the_code(owner_db):
    assert set(owner_db.execute("SELECT from_state, to_state FROM txn.allowed_transition").fetchall()) == pairs()


def test_database_refuses_every_other_move(owner_db, flow):
    tid = flow.draft(flow.new_investor())
    owner_db.execute("CREATE TEMP TABLE probe (LIKE txn.subscription INCLUDING DEFAULTS)")
    owner_db.execute("INSERT INTO probe SELECT * FROM txn.subscription WHERE id = %s", (tid,))
    owner_db.execute("CREATE TRIGGER t BEFORE UPDATE ON probe FOR EACH ROW EXECUTE FUNCTION txn.check_transition()")
    owner_db.commit()
    refused = 0
    for a, b in itertools.permutations([s.value for s in State], 2):
        owner_db.execute("ALTER TABLE probe DISABLE TRIGGER t")
        owner_db.execute("UPDATE probe SET state = %s", (a,))
        owner_db.execute("ALTER TABLE probe ENABLE TRIGGER t")
        owner_db.commit()
        try:
            owner_db.execute("UPDATE probe SET state = %s", (b,))
            assert (a, b) in pairs()
        except psycopg.errors.CheckViolation:
            assert (a, b) not in pairs()
            refused += 1
        owner_db.rollback()
    assert refused == 17 * 16 - 32


def test_new_transactions_start_as_drafts(owner_db):
    with pytest.raises(psycopg.errors.CheckViolation):
        owner_db.execute("INSERT INTO txn.subscription (id, state) VALUES (gen_random_uuid(), 'SETTLED')")
