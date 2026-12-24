from datetime import timedelta
from decimal import Decimal as D

import pytest

from aitp.contexts.approval import service as approval
from aitp.contexts.ledger import service as ledger
from aitp.contexts.position import service as position
from aitp.contexts.settlement import service as settlement
from aitp.contexts.transaction import service as transaction
from aitp.platform import audit, clock
from aitp.platform.db import session_scope
from aitp.platform.errors import Conflict, DomainError, Forbidden, NotFound
from aitp.seed import as_persona


def test_successful_subscription(flow):
    who = flow.new_investor()
    tid = flow.submit(who)
    assert flow.get(tid)["state"] == "APPROVAL_PENDING"
    assert flow.cash(who) == (D(975000), D(25000))
    flow.approve(tid)
    flow.settle(tid)
    assert flow.get(tid)["state"] == "RECONCILIATION_PENDING"
    flow.reconcile()
    row = flow.get(tid)
    assert row["state"] == "RECONCILED"
    assert flow.cash(who) == (D(975000), D(0))
    assert flow.purposes(tid) == ["INSTRUCT", "RECORD_INTEREST", "RESERVE", "SETTLE_CASH"]
    with session_scope() as s:
        [held] = position.list_all(s, who.id)
        assert (held["committed"], held["funded"], held["unfunded"]) == (D(100000), D(25000), D(75000))
        assert ledger.trial_balance(s)["balanced"]
        assert ledger.stored_balances_match_journals(s)
        assert audit.verify(s, f"transaction:{tid}")
        states = [x["to_state"] for x in transaction.timeline(s, tid)]
    assert states == [
        "DRAFT",
        "SUBMITTED",
        "ELIGIBILITY_PENDING",
        "ELIGIBILITY_APPROVED",
        "FUNDING_PENDING",
        "FUNDING_RESERVED",
        "APPROVAL_PENDING",
        "APPROVED",
        "SETTLEMENT_PENDING",
        "SETTLED",
        "RECONCILIATION_PENDING",
        "RECONCILED",
    ]


def test_ineligible_investor_stops_and_can_be_closed(flow):
    who = flow.new_investor(qualified_purchaser=False)
    tid = flow.submit(who, fund="HBC2", commitment="500000")
    row = flow.get(tid)
    assert row["state"] == "ELIGIBILITY_REJECTED"
    assert "qualified purchaser" in row["status_reason"].lower()
    assert flow.purposes(tid) == []
    with session_scope() as s:
        assert position.list_all(s, who.id) == []
        with pytest.raises(Conflict):
            transaction.instruct(s, tid, as_persona("tomas"))
    flow.act(transaction.close, tid, "priya", "Investor told")
    assert flow.get(tid)["state"] == "REJECTED"


def test_short_cash_raises_exception_then_retry_succeeds(flow):
    who = flow.new_investor(cash="1000")
    tid = flow.submit(who)
    row = flow.get(tid)
    assert (row["state"], row["origin_state"]) == ("EXCEPTION", "FUNDING_PENDING")
    assert flow.purposes(tid) == []
    with session_scope() as s:
        ledger.deposit(s, who.accounts[0]["number"], D(50000), f"top-up-{tid}", clock.today())
    flow.run()
    flow.act(transaction.retry, tid, "marcus", "Deposit arrived")
    assert flow.get(tid)["state"] == "APPROVAL_PENDING"


def test_funding_window_expires(flow):
    tid = flow.submit(flow.new_investor(cash="1000"))
    with clock.shifted(timedelta(days=8)), session_scope() as s:
        transaction.run_deadlines(s)
    flow.run()
    assert flow.get(tid)["state"] == "FAILED"


def test_rejection_returns_the_cash(flow):
    who = flow.new_investor()
    tid = flow.submit(who)
    with session_scope() as s, pytest.raises(DomainError):
        approval.decide(s, as_persona("marcus"), tid, False, "")
    with session_scope() as s:
        approval.decide(s, as_persona("marcus"), tid, False, "Source of funds")
    flow.run()
    row = flow.get(tid)
    assert (row["state"], row["undo_status"]) == ("REJECTED", "COMPLETE")
    assert flow.cash(who) == (D(1000000), D(0))


def test_sponsor_rejection_reverses_both_journals(flow):
    who = flow.new_investor()
    tid = flow.settled(who, mode="reject")
    row = flow.get(tid)
    assert (row["state"], row["undo_status"]) == ("FAILED", "COMPLETE")
    assert flow.cash(who) == (D(1000000), D(0))
    assert flow.purposes(tid) == ["INSTRUCT", "RESERVE", "REVERSE_INSTRUCT", "REVERSE_RESERVE"]


def test_partial_settlement_needs_two_people(flow):
    who = flow.new_investor()
    tid = flow.settled(who, mode="partial")
    assert flow.get(tid)["state"] == "EXCEPTION"
    with session_scope() as s, pytest.raises(DomainError):
        transaction.abandon(s, tid, as_persona("marcus"), "no")
    with session_scope() as s, pytest.raises(Forbidden):
        transaction.accept_partial(s, tid, as_persona("marcus"))
    flow.act(transaction.accept_partial, tid, "tomas")
    flow.act(transaction.accept_partial, tid, "marcus")
    row = flow.get(tid)
    assert row["state"] == "RECONCILIATION_PENDING"
    assert (row["settled_amount"], row["settled_commitment"]) == (D(20000), D(80000))
    assert flow.cash(who) == (D(980000), D(0))
    flow.reconcile()
    assert flow.get(tid)["state"] == "RECONCILED"


def test_sponsor_silence_times_out_and_retry_resends_same_instruction(flow):
    tid = flow.settled(flow.new_investor(), mode="silent")
    assert flow.get(tid)["state"] == "SETTLEMENT_PENDING"
    with clock.shifted(timedelta(days=6)), session_scope() as s:
        transaction.run_deadlines(s)
    assert flow.get(tid)["state"] == "EXCEPTION"
    flow.sponsor.book.modes[str(tid)] = "confirm"
    flow.act(transaction.retry, tid, "marcus", "Sponsor is back")
    assert len([o for o in flow.sponsor.book.orders.values() if o.transaction_id == tid]) == 1
    flow.sponsor.answer()
    flow.run()
    assert flow.get(tid)["state"] == "RECONCILIATION_PENDING"
    assert flow.purposes(tid).count("INSTRUCT") == 1


def test_sponsor_outage_ends_in_exception_not_a_lost_transaction(flow):
    tid = flow.submit(flow.new_investor())
    flow.approve(tid)
    flow.sponsor.fail_next = 3
    flow.act(transaction.instruct, tid, "tomas")
    assert flow.get(tid)["state"] == "EXCEPTION"
    flow.act(transaction.retry, tid, "marcus", "Outage over")
    flow.sponsor.answer()
    flow.run()
    assert flow.get(tid)["state"] == "RECONCILIATION_PENDING"


def test_cancel_during_an_automatic_step_waits(flow):
    who = flow.new_investor()
    tid = flow.draft(who)
    with session_scope() as s:
        transaction.submit(s, tid, as_persona("priya"))
        assert transaction.cancel(s, tid, as_persona("priya"), "Changed mind")["state"] == "SUBMITTED"
    flow.run()
    row = flow.get(tid)
    assert (row["state"], row["undo_status"]) == ("CANCELLED", "COMPLETE")
    assert flow.cash(who) == (D(1000000), D(0))


def test_segregation_of_duties(flow):
    who = flow.new_investor()
    tid = flow.submit(who, fund="CSD1", commitment="1000000")
    with session_scope() as s:
        assert approval.get(s, tid)["required_roles"] == [
            "operations_manager",
            "compliance_officer",
            "finance_controller",
        ]
    with session_scope() as s, pytest.raises(Forbidden):
        approval.decide(s, as_persona("priya"), tid, True, None)
    flow.approve(tid, "marcus")
    with session_scope() as s, pytest.raises(Forbidden):
        approval.decide(s, as_persona("marcus"), tid, True, None)
    with session_scope() as s, pytest.raises(Conflict):
        transaction.instruct(s, tid, as_persona("tomas"))
    flow.approve(tid, "helena", "grace")
    assert flow.get(tid)["state"] == "APPROVED"


def test_delegate_cannot_approve_own_work(flow):
    today = clock.today()
    with session_scope() as s:
        approval.delegate(s, as_persona("marcus"), "operations_manager", "priya", today, today)
        approval.delegate(s, as_persona("marcus"), "operations_manager", "owen", today, today)
    tid = flow.submit(flow.new_investor())
    with session_scope() as s, pytest.raises(Forbidden):
        approval.decide(s, as_persona("priya"), tid, True, None)
    flow.approve(tid, "owen")
    with session_scope() as s:
        assert approval.get(s, tid)["decisions"][0]["on_behalf_of"] == "marcus"


def test_approval_needs_a_recent_code(flow):
    from dataclasses import replace

    tid = flow.submit(flow.new_investor())
    with session_scope() as s, pytest.raises(Forbidden) as error:
        approval.decide(s, replace(as_persona("marcus"), strong_auth_at=None), tid, True, None)
    assert error.value.code == "step_up_required"


def test_investor_cannot_touch_another_investors_transaction(flow):
    tid = flow.draft(flow.new_investor())
    with session_scope() as s, pytest.raises(NotFound):
        transaction.submit(s, tid, as_persona("eleanor"))


def test_unknown_or_conflicting_sponsor_reply_is_refused(flow):
    tid = flow.settled(flow.new_investor())
    with session_scope() as s:
        sent = settlement.get(s, tid)
    with session_scope() as s, pytest.raises(DomainError) as error:
        settlement.record_reply(
            s,
            settlement.SponsorReply(
                instruction_id=sent["id"], status="CONFIRMED", amount=D(1), sponsor_reference="other"
            ),
            "API",
        )
    assert error.value.code == "reply_conflict"


def test_capital_call_and_distribution(flow):
    who = flow.new_investor()
    flow.settled(who)
    with session_scope() as s:
        pid = position.list_all(s, who.id)[0]["id"]
        with pytest.raises(DomainError):
            position.request_activity(s, as_persona("tomas"), pid, "CAPITAL_CALL", D(75001))
        position.request_activity(s, as_persona("tomas"), pid, "CAPITAL_CALL", D(15000))
        position.request_activity(s, as_persona("grace"), pid, "DISTRIBUTION", D(2000))
    flow.run()
    with session_scope() as s:
        [held] = position.list_all(s, who.id)
        account = who.accounts[0]["number"]
        assert ledger.interests_at_cost(s, account) == held["funded"] == D(40000)
    assert (held["unfunded"], held["distributed"]) == (D(60000), D(2000))
    assert flow.cash(who) == (D(962000), D(0))
