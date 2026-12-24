import json
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest

from aitp.contexts.reconciliation import service as recon
from aitp.contexts.reconciliation.matching import Internal, compare
from aitp.partner import batch
from aitp.platform import clock
from aitp.platform.db import session_scope
from aitp.platform.errors import DomainError, Forbidden
from aitp.seed import as_persona

OURS = Internal(D(100), D(100), D(100))


@pytest.mark.parametrize(
    ("ours", "sponsor", "bank", "late", "outcome", "types"),
    [
        (OURS, [D(100)], [D(100)], False, "MATCHED", []),
        (OURS, [D("100.01")], [D(100)], False, "MATCHED_IN_TOLERANCE", []),
        (OURS, [D("100.02")], [D(100)], False, "BREAK", ["AMOUNT_MISMATCH"]),
        (OURS, [], [D(100)], False, "IN_TRANSIT", []),
        (OURS, [], [D(100)], True, "BREAK", ["MISSING_EXTERNAL"]),
        (OURS, [D(100), D(100)], [D(100)], False, "BREAK", ["DUPLICATE_EXTERNAL"]),
        (Internal(D(100), D(90), D(100)), [D(100)], [D(100)], False, "BREAK", ["LEDGER_MISMATCH"]),
        (Internal(D(100), D(100), None), [D(100)], [D(100)], False, "BREAK", ["POSITION_MISMATCH"]),
    ],
)
def test_matching(ours, sponsor, bank, late, outcome, types):
    verdict = compare(ours, sponsor, bank, D("0.01"), late)
    assert (verdict.outcome, [b[0] for b in verdict.breaks]) == (outcome, types)


def the_break(tid):
    with session_scope() as s:
        [row] = recon.breaks(s, transaction_id=tid)
        return row


def test_mismatch_is_investigated_and_resolved_by_two_people(flow):
    tid = flow.settled(flow.new_investor(), mode="mismatch")
    flow.reconcile()
    assert flow.get(tid)["state"] == "EXCEPTION"
    row = the_break(tid)
    assert (row["type"], row["difference"]) == ("AMOUNT_MISMATCH", D(-250))
    with session_scope() as s, pytest.raises(DomainError):
        recon.propose(s, as_persona("priya"), row["id"], "DISCARD_EXTERNAL", "Wrong kind of fix")
    with session_scope() as s:
        recon.propose(s, as_persona("priya"), row["id"], "SPONSOR_CORRECTION", "Sponsor sent a corrected line")
    with session_scope() as s, pytest.raises(Forbidden):
        recon.decide(s, as_persona("marcus"), row["id"], True)
    with session_scope() as s:
        recon.decide(s, as_persona("grace"), row["id"], True)
    flow.run()
    assert flow.get(tid)["state"] == "RECONCILED"
    with session_scope() as s:
        lines = [(x["status"], x["amount"]) for x in recon.external_for(s, str(tid)) if x["source"] == "SPONSOR"]
    assert lines == [("CORRECTED", D(24750)), ("ACTIVE", D(25000))]


def test_same_break_is_not_opened_twice(flow):
    tid = flow.settled(flow.new_investor(), mode="mismatch")
    flow.reconcile()
    from aitp.contexts.transaction import service as transaction

    flow.act(transaction.retry, tid, "marcus", "Look again")
    flow.reconcile()
    the_break(tid)


def test_late_statement_is_a_break_only_after_the_grace_period(flow):
    tid = flow.settled(flow.new_investor())
    with session_scope() as s:
        recon.run(s)
    flow.run()
    assert flow.get(tid)["state"] == "RECONCILIATION_PENDING"
    with clock.shifted(timedelta(hours=25)):
        with session_scope() as s:
            recon.run(s)
        flow.run()
    assert flow.get(tid)["state"] == "EXCEPTION"
    with session_scope() as s:
        assert {b["type"] for b in recon.breaks(s, transaction_id=tid)} == {"MISSING_EXTERNAL"}


def test_duplicate_statement_line_can_be_discarded(flow):
    tid = flow.settled(flow.new_investor())
    line = next(r for r in flow.sponsor.statement() if r["source"] == "SPONSOR" and r["transaction_ref"] == str(tid))
    flow.sponsor.book.records.append({**line, "external_id": line["external_id"] + "-B"})
    flow.reconcile()
    row = the_break(tid)
    assert row["type"] == "DUPLICATE_EXTERNAL"
    with session_scope() as s:
        recon.propose(s, as_persona("priya"), row["id"], "DISCARD_EXTERNAL", "Listed twice by the sponsor")
    with session_scope() as s:
        recon.decide(s, as_persona("grace"), row["id"], True)
    flow.run()
    assert flow.get(tid)["state"] == "RECONCILED"
    with session_scope() as s:
        active = [x for x in recon.external_for(s, str(tid)) if x["status"] == "ACTIVE"]
    assert sorted(x["source"] for x in active) == ["BANK", "SPONSOR"]


def test_unknown_outside_record(flow):
    ref = str(uuid.uuid4())
    flow.sponsor.book.records.append(
        {
            "source": "SPONSOR",
            "external_id": f"GHOST-{ref[:6]}",
            "transaction_ref": ref,
            "fund_code": "NGP4",
            "amount": "900.00",
            "value_date": "2026-01-05",
        }
    )
    flow.reconcile()
    with session_scope() as s:
        assert any(b["type"] == "UNMATCHED_EXTERNAL" and ref[:6] in b["detail"] for b in recon.breaks(s))


def test_preview_saves_nothing(flow):
    flow.settled(flow.new_investor())
    with session_scope() as s:
        before = recon.summary(s)
        assert recon.preview(s)["saved"] is False
        assert recon.summary(s) == before


def record(n, **kw):
    return {
        "source": "SPONSOR",
        "external_id": f"{uuid.uuid4()}",
        "transaction_ref": str(uuid.uuid4()),
        "fund_code": "NGP4",
        "amount": f"{n}.00",
        "value_date": "2026-01-05",
        **kw,
    }


@pytest.mark.parametrize("name", ["statement.csv", "statement.json"])
def test_file_loads_once(tmp_path, name):
    path = batch.write_file(tmp_path, name, [record(10), record(20)])
    manifest = json.loads((tmp_path / f"{name}.manifest.json").read_text())
    assert batch.process(name, path.read_bytes(), manifest)["status"] == "LOADED"
    assert batch.process("renamed-" + name, path.read_bytes(), manifest)["status"] == "DUPLICATE"


def test_altered_or_incomplete_file_is_rejected_whole(tmp_path):
    path = batch.write_file(tmp_path, "s.csv", [record(10), record(20)])
    manifest = json.loads((tmp_path / "s.csv.manifest.json").read_text())
    body = path.read_bytes()
    assert batch.process("s.csv", body.replace(b"10.00", b"11.00"), manifest)["status"] == "REJECTED"
    assert batch.process("s.csv", body, {**manifest, "record_count": 3})["status"] == "REJECTED"
    assert batch.process("s.csv", body, {**manifest, "amount_total": "31"})["status"] == "REJECTED"
    assert batch.process("s.csv", body, {})["status"] == "REJECTED"


def test_bad_rows_are_reported_and_good_rows_load(tmp_path):
    path = batch.write_file(tmp_path, "p.csv", [record(10), record(20, value_date="not-a-date")])
    manifest = json.loads((tmp_path / "p.csv.manifest.json").read_text())
    result = batch.process("p.csv", path.read_bytes(), manifest)
    assert (result["status"], result["loaded"]) == ("PARTIAL", 1)
    assert "value_date" in result["problems"][0]


def test_a_sponsor_line_that_arrives_early_is_not_a_break(flow):
    tid = flow.submit(flow.new_investor(), mode="partial")
    flow.approve(tid)
    flow.settle(tid)
    assert flow.get(tid)["state"] == "EXCEPTION"
    flow.reconcile()
    with session_scope() as s:
        ours = {r["external_id"] for r in reconciliation.external_for(s, str(tid))}
        flagged = {
            x["id"]
            for b in reconciliation.breaks(s)
            for v in b["sources"].values()
            if isinstance(v, list)
            for x in v
            if isinstance(x, dict)
        }
    assert ours and not ours & flagged
