---
code: RUN-EXC
title: Exception Handling Runbook
version: "1.5"
kind: PROCEDURE
audience: all_staff
---
SYNTHETIC DOCUMENT FOR DEMONSTRATION.

## Finding the cause
Open the transaction and read the reason on its last state change. An exception remembers the step it came from, and only that step can be retried.

## Processing failure
When a message fails five times it is stored as a dead letter and the transaction becomes an exception. Fix the cause first. Then replay the dead letter or retry the transaction. Both are safe because the ledger posts each request once.

## Abandoning a transaction
An operations manager may abandon an exception before the sponsor has confirmed. Posted journals are reversed. After confirmation a transaction cannot be abandoned and must be settled or reconciled.
