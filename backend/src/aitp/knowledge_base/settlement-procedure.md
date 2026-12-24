---
code: PRC-STL
title: Settlement Procedure
version: "2.4"
kind: PROCEDURE
audience: all_staff
---
SYNTHETIC DOCUMENT FOR DEMONSTRATION.

## Before instructing
A settlement officer confirms that eligibility is current, all approvals are recorded and the cash reservation is active. The officer must not have prepared the transaction. An eligibility decision older than 30 days must be repeated.

## Sending the instruction
The instruction carries one ID for its whole life. If the sponsor does not answer, operations sends the same ID again. A new ID is never created for the same subscription, because the sponsor could treat it as a second order.

## No answer from the sponsor
After three business days without an answer the transaction becomes an exception. The operations manager contacts the sponsor, then retries with the same instruction ID.

## Partial acceptance
A sponsor may accept less than the instructed amount when a closing is oversubscribed. The settlement officer proposes accepting the partial amount and an operations manager confirms. The remainder returns to the investor's available cash and the commitment is reduced in proportion.

## Sponsor rejection
When the sponsor rejects, the workflow reverses the instruction journal and then the reservation journal. The investor's available cash is restored in full.

## Duplicate confirmation
A sponsor may send the same confirmation more than once. The platform records each receipt and posts to the ledger once. No action is needed.
