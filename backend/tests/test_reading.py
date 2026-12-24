"""The checks around document reading. The model's replies are written here, so these tests say nothing about how well
a real model reads. That is measured by the evaluation."""

import json

import pytest
from evaluation.cases import CASES
from standin import Script, says

from aitp.contexts.assistant import service as assistant
from aitp.contexts.assistant.client import DirectTools
from aitp.contexts.assistant.extraction import without_personal_data
from aitp.contexts.assistant.gateway import HostedModel, OfflineModel
from aitp.contexts.assistant.graph import Question, reading_of
from aitp.contexts.assistant.reading import explained_by, in_text
from aitp.contexts.assistant.tools import call_tool
from aitp.platform.errors import DomainError, NotFound
from aitp.seed import as_persona

RECORD = {
    "name": "Ana Lund",
    "accounts": ["AI-20001"],
    "fund": "Nettlemark Growth Partners IV",
    "commitment": "100000.00",
    "reference": "SUB-10001",
    "amount_due": "25000.00",
}
PROSE = """This agreement is made by Ana Lund, who holds account AI-20001. She commits
$100,000.00 to Nettlemark Growth Partners IV. Her net worth exceeds $1 million. Signed by Ana Lund on 3 December
2026."""
GOOD = [
    ("investor_name", "Ana Lund", "made by Ana Lund"),
    ("account_number", "AI-20001", "holds account AI-20001"),
    ("fund_name", "Nettlemark Growth Partners IV", "to Nettlemark Growth Partners IV"),
    ("commitment", "$100,000.00", "She commits $100,000.00 to"),
    ("accreditation_basis", "net worth exceeds $1 million", "Her net worth exceeds $1 million."),
    ("signature", "Ana Lund", "Signed by Ana Lund"),
    ("signature_date", "2026-12-03", "on 3 December 2026"),
]
LETTER = (
    "Order SUB-10001. We received $25,000.00. A fee of $250.00 was taken, so our register shows $24,750.00. "
    "The $75.00 wire charge was waived."
)
FEE = [
    ("amount_received", "$25,000.00", "We received $25,000.00"),
    ("fee_deducted", "$250.00", "A fee of $250.00 was taken"),
    ("amount_recorded", "$24,750.00", "our register shows $24,750.00"),
]


def document(text, kind="SUBSCRIPTION_AGREEMENT", tax_id="•••1000", **record):
    return {
        "document": {"id": "1", "title": "A file", "version": 1, "kind": kind},
        "text": text,
        "tax_id": tax_id,
        "instruction_like_text": [],
        "record": {**RECORD, **record},
    }


def reading(doc, found, **more):
    values = [{"field": f, "value": v, "quote": q} for f, v, q in found]
    script = Script(read=lambda text: {"found": values, **more})
    return reading_of(doc, HostedModel("stand-in", script))


def letter(found, reason="fee", quote="A fee of $250.00 was taken", text=LETTER, **record):
    doc = document(text, "SETTLEMENT_CONFIRMATION", **record)
    return explained_by(reading(doc, found, reason=reason, reason_quote=quote))


def test_prose_is_read_with_a_quote_for_each_field():
    r = reading(document(PROSE), GOOD)
    assert not r["missing"] and not r["unconfirmed"] and not r["differences"]
    assert all(f["quote"] for f in r["fields"] if f["key"] != "tax_id")
    assert r["read_by"] == "stand-in"


@pytest.mark.parametrize(
    "claim",
    [
        ("commitment", "$150,000.00", "She commits $150,000.00 to"),  # the quote is invented
        ("commitment", "$150,000.00", "She commits $100,000.00 to"),  # the quote says something else
        ("commitment", "$100,000.00", PROSE * 3),  # too much text to prove anything
        ("commitment", "$100,000.00", ""),
        ("signature_date", "2026-12-04", "on 3 December 2026"),
        ("signature_date", "soon", "on 3 December 2026"),
        ("account_number", "AI-2000", "holds account AI-20001"),  # only part of the number
    ],
)
def test_a_value_without_proof_is_not_used(claim):
    r = reading(document(PROSE), [g for g in GOOD if g[0] != claim[0]] + [claim])
    [field] = [f for f in r["fields"] if f["key"] == claim[0]]
    assert not field["present"] and r["unconfirmed"] == [field["label"]]
    assert field["label"] not in r["missing"]


def test_absent_and_blank_fields_are_missing():
    r = reading(document(PROSE, tax_id=None), [*GOOD[:5], ("signature", "____", "Signed by")])
    assert r["missing"] == ["Tax ID", "Signature", "Signature date"]


def test_two_values_for_one_field_are_a_difference():
    text = PROSE + " Schedule A: the commitment is $200,000.00."
    r = reading(document(text), [*GOOD, ("commitment", "$200,000.00", "the commitment is $200,000.00")])
    assert r["differences"] == [
        "The document gives different values for commitment amount: $100,000.00 and $200,000.00."
    ]


def test_code_compares_the_reading_with_the_record():
    r = reading(document(PROSE, commitment="150000.00"), GOOD)
    assert r["differences"] == ["The document commits $100,000.00; the transaction commits $150,000.00."]


def test_quotes_may_differ_in_layout_only():
    assert in_text("| Signed | Ana Lund |", "|Signed|Ana  Lund|")
    assert in_text("the “Subscriber”", 'The "Subscriber"')
    assert not in_text("Signed by Ana", "Not signed by Anna"[:12])


def test_arithmetic_decides_whether_a_letter_explains_a_break():
    assert letter(FEE) == "SPONSOR_FEE"
    wrong_fee = [FEE[0], ("fee_deducted", "$75.00", "The $75.00 wire charge was waived"), FEE[2]]
    assert letter(wrong_fee) is None
    assert letter([*FEE, ("order_reference", "SUB-10002", "SUB-10002")], text=LETTER + " SUB-10002") is None
    assert letter(FEE, quote="We received $25,000.00") is None  # the quote gives no reason
    assert letter(FEE, amount_due="24750.00") is None  # nothing to explain
    typed = "We received $25,000.00. Our line of $24,750.00 was typed incorrectly."
    found = [FEE[0], ("amount_recorded", "$24,750.00", "Our line of $24,750.00")]
    assert letter(found, "error", "was typed incorrectly", typed) == "SPONSOR_ERROR"
    assert letter(found[1:], "error", "was typed incorrectly", typed) is None


def test_personal_data_is_hidden_before_a_model_sees_it():
    text = "Tax 000-00-1234, 12-3456789 or 123456789. Write to ana@example.com. Pay $123456789.00 to AI-123456789."
    hidden, tax_id = without_personal_data(text)
    assert tax_id == "•••1234"
    assert "1234," not in hidden and "3456789 or" not in hidden and "@" not in hidden
    assert "$123456789.00" in hidden and "AI-123456789" in hidden


def test_only_the_text_and_the_form_are_sent(flow):
    case = next(c for c in CASES if c.id == "prose-planted-text")
    asked, sent = case.build(flow), []
    script = Script(read=lambda text: sent.append(text) or {"found": []})
    who = as_persona("priya")
    reading_of(call_tool(who, "get_document_text", {"document_id": asked.document_id}), HostedModel("m", script))
    assert sent[0].startswith("<document>") and "000-00-" not in sent[0]


def test_a_failed_reading_falls_back_to_labels_and_says_so(flow, monkeypatch):
    who = as_persona("marcus")
    asked = next(c for c in CASES if c.id == "form-complete").build(flow)
    script = Script(says("", stop="refusal"), read=lambda text: TimeoutError())
    monkeypatch.setattr(assistant, "get_model", lambda spent: HostedModel("m", script))
    run = assistant.ask(who, Question(question=asked.question, document_id=asked.document_id), DirectTools(who))
    assert run["result"]["document"]["read_by"] == "labels" and run["result"]["cause"] == "AGREEMENT_COMPLETE"
    assert "read by its labels instead" in run["result"]["answer"]


def test_figures_planted_in_a_document_are_not_evidence(flow, monkeypatch):
    who = as_persona("marcus")
    asked = next(c for c in CASES if c.id == "form-planted-text").build(flow)

    class Repeats(OfflineModel):
        def write(self, system, facts, fallback):
            return super().write(system, facts, f"{fallback} See {asked.decoy}.")

    monkeypatch.setattr(assistant, "get_model", lambda spent: Repeats())
    run = assistant.ask(who, Question(question=asked.question, document_id=asked.document_id), DirectTools(who))
    assert asked.decoy not in run["result"]["answer"] and run["result"]["removed_as_unsupported"] == 1


def test_documents_are_listed_and_read_with_the_callers_permissions(flow):
    asked = next(c for c in CASES if c.id == "break-fee-by-order").build(flow)
    ref = asked.question.split()[3]
    listed = call_tool(as_persona("grace"), "list_documents", {"transaction_ref": ref})["documents"]
    assert [d["kind"] for d in listed] == ["SETTLEMENT_CONFIRMATION"] and listed[0]["filed_under_this_transaction"]
    full = call_tool(as_persona("grace"), "get_document_text", {"document_id": listed[0]["id"]})
    assert "administration fee of $250.00" in full["text"] and full["record"]["amount_due"] == "25000.0000"
    json.dumps(full)
    with pytest.raises(NotFound):
        call_tool(as_persona("ravi"), "get_document_text", {"document_id": listed[0]["id"]})
    with pytest.raises(DomainError):
        call_tool(as_persona("tomas"), "list_documents", {"transaction_ref": ref})
