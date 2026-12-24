# Ledger

The ledger is double entry and append-only. Investor cash is a liability, because the platform holds it for the investor.

## Accounts

| Code | Account | Type | May go below zero |
|---|---|---|---|
| 1000 | Cash at bank | Asset | No |
| 2100.{account} | Investor cash, available | Liability | No |
| 2110.{account} | Investor cash, reserved | Liability | No |
| 2200.{fund} | Payable to sponsor | Liability | No |
| 5900 | Reconciliation adjustments | Expense | Yes |
| 9000.{fund} | Fund interests held | Memo | No |
| 9100.{account} | Fund interests owed to investors | Memo | No |

The 9000 accounts record custody at cost. They balance among themselves and do not mix with cash.

## A $100,000 commitment with a $25,000 call

| Step | Debit | Credit | Amount |
|---|---|---|---|
| Reserve | 2100 Available | 2110 Reserved | $25,000 |
| Instruct | 2110 Reserved | 2200 Payable to sponsor | $25,000 |
| Settle cash | 2200 Payable to sponsor | 1000 Cash at bank | $25,000 |
| Record interest | 9000 Interests held | 9100 Interests owed | $25,000 |

```mermaid
flowchart LR
    A[2100 Available] -->|reserve| B[2110 Reserved] -->|instruct| C[2200 Payable to sponsor] -->|settle| D[1000 Bank]
    C -.->|refused or partial: money returns| A
    B -.->|cancelled or rejected: reversed| A
```

## Rules, and who enforces them

| Rule | Application | Database |
|---|---|---|
| Debits equal credits | Checked before posting | Trigger at commit |
| Journals never change | No update code exists | Trigger refuses update, delete and truncate, for every role |
| One journal per reference and purpose | Compares a content hash | Unique constraint |
| No account below its floor | Locks accounts in order, then checks | Check constraint |
| Only the ledger writes | Single `PostJournals` handler | Separate `aitp_ledger` role; the application role cannot insert |

`PostJournals` can carry several journals. They all post or none does.

## Corrections

A correction is a new journal. Someone in operations requests a reversal or an adjustment with a reason, and a finance controller approves it with a one-time code. Nobody can approve their own request. A journal can be reversed once.

## Proof

The control report on the Operations screen recomputes every balance from the journals and compares it with the stored balances. It also checks that every settled transaction was eligible, approved and independently reviewed, and that the audit chains are intact.
