"""The closed list of causes an investigation can report. Screens, checks and the evaluation all use these codes."""

CAUSES: dict[str, str] = {
    "INSUFFICIENT_CASH": "The investor's cash does not cover the amount due",
    "AWAITING_APPROVAL": "A required approval is still missing",
    "AWAITING_INSTRUCTION": "Approved, but nobody has released the settlement instruction",
    "AWAITING_SPONSOR": "The sponsor has not answered the instruction",
    "SPONSOR_REJECTED": "The sponsor rejected the order",
    "PARTIAL_SETTLEMENT": "The sponsor accepted only part of the amount",
    "ELIGIBILITY_FAILED": "The rule engine rejected the investor",
    "ELIGIBILITY_EVIDENCE_CHANGED": "The recorded rejection rests on evidence that has since changed",
    "SPONSOR_FEE": "The sponsor deducted a fee",
    "SPONSOR_ERROR": "The sponsor reported a wrong figure",
    "CASH_BREAK": "The bank statement differs from the ledger",
    "DUPLICATE_LINE": "An outside statement lists the transaction twice",
    "MISSING_LINE": "An expected statement line has not arrived",
    "UNKNOWN_LINE": "An outside record matches nothing that was settled",
    "AGREEMENT_COMPLETE": "The agreement is complete and matches the record",
    "AGREEMENT_INCOMPLETE": "The agreement lacks a required field",
    "AGREEMENT_DIFFERS": "The agreement contradicts itself or the record, or its signature is out of date",
    "NOT_ESTABLISHED": "The evidence does not settle the cause",
}
