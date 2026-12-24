---
code: PRC-FND
title: Funding and Cash Reservation Procedure
version: "1.8"
kind: PROCEDURE
audience: all_staff
---
SYNTHETIC DOCUMENT FOR DEMONSTRATION.

## Reservation
Cash is reserved by a journal that moves it from available to reserved. The ledger refuses the journal if available cash would fall below zero. No other system decides whether cash is available.

## Insufficient cash
When cash is short the transaction becomes an exception and operations is alerted. Nothing is posted. The investor has five business days to add cash. After a deposit arrives, an operations manager retries. If the window ends, the transaction fails.

## Release
Rejected, cancelled and failed transactions release their reservation through a reversing journal. The original journal stays in the ledger.
