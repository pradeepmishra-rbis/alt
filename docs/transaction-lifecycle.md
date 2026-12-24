# Transaction lifecycle

A subscription has 17 states and [32 allowed transitions](transitions.md). No API call can set a state. A caller asks for an action, the state machine checks the current state and the caller's role, and PostgreSQL checks the pair of states again.

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> SUBMITTED: submit
    DRAFT --> CANCELLED: cancel or expire
    SUBMITTED --> ELIGIBILITY_PENDING
    ELIGIBILITY_PENDING --> ELIGIBILITY_APPROVED: all rules pass
    ELIGIBILITY_PENDING --> ELIGIBILITY_REJECTED: a rule fails
    ELIGIBILITY_REJECTED --> ELIGIBILITY_PENDING: re-evaluate
    ELIGIBILITY_REJECTED --> REJECTED: close
    ELIGIBILITY_APPROVED --> FUNDING_PENDING
    FUNDING_PENDING --> FUNDING_RESERVED: cash held
    FUNDING_RESERVED --> APPROVAL_PENDING
    APPROVAL_PENDING --> APPROVED: last approval
    APPROVAL_PENDING --> REJECTED: any refusal
    APPROVAL_PENDING --> CANCELLED: cancel
    APPROVED --> SETTLEMENT_PENDING: release instruction
    APPROVED --> CANCELLED: cancel
    SETTLEMENT_PENDING --> SETTLED: journals posted
    SETTLEMENT_PENDING --> FAILED: sponsor refuses
    SETTLED --> RECONCILIATION_PENDING
    RECONCILIATION_PENDING --> RECONCILED: five records agree
    RECONCILED --> [*]
    REJECTED --> [*]
    CANCELLED --> [*]
    FAILED --> [*]

    ELIGIBILITY_PENDING --> EXCEPTION
    FUNDING_PENDING --> EXCEPTION
    APPROVED --> EXCEPTION
    SETTLEMENT_PENDING --> EXCEPTION
    RECONCILIATION_PENDING --> EXCEPTION
    EXCEPTION --> SETTLED: partial accepted
    EXCEPTION --> RECONCILED: break resolved
    EXCEPTION --> FAILED: abandon
```

The diagram leaves out the five retry transitions. Retry returns a transaction to the state where it stopped, and nowhere else.

## Waiting, retrying and undoing

| State | If nothing happens | What a person can do | What is undone |
|---|---|---|---|
| Draft | Cancelled after 30 days | Submit or cancel | Nothing was posted |
| Eligibility pending | Exception after 15 minutes | Wait | Nothing was posted |
| Eligibility rejected | Closed after 30 days | Fix the facts and re-evaluate, or close | Nothing was posted |
| Funding pending | Exception after 15 minutes | Wait. A cancel asked for here takes effect at the next safe point | Reservation, if posted |
| Exception from funding | Abandoned after 5 business days | Add cash and retry, or abandon | Nothing was posted |
| Approval pending | Alert after 2 business days | Approve, reject or cancel | Reservation is reversed |
| Approved | Waits | Release or cancel | Reservation is reversed |
| Settlement pending | Exception after 3 business days | Wait for the sponsor. Cancel is refused | Both journals are reversed if the sponsor refuses |
| Settled and later | Waits for matching | Resolve breaks | Corrections are new journals |

Undoing always means posting a new journal with the sides swapped. Nothing is deleted. The audit trail records the actor, role, time and reason of every step.

## The happy path

```mermaid
sequenceDiagram
    autonumber
    actor Analyst
    participant T as Transaction
    participant E as Eligibility
    participant F as Funding
    participant L as Ledger
    participant A as Approval
    actor Manager
    participant S as Settlement
    actor Officer as Settlement officer
    participant X as Sponsor (simulated)
    participant P as Position
    participant R as Reconciliation

    Analyst->>T: submit
    T->>E: EvaluateEligibility
    E-->>T: EligibilityValidated
    T->>F: ReserveFunds
    F->>L: PostJournals (reserve)
    L-->>F: LedgerPosted
    F-->>T: FundingReserved
    T->>A: RequestApproval
    Manager->>A: approve, with one-time code
    A-->>T: TransactionApproved
    Officer->>T: release, with one-time code
    T->>S: SendSettlementInstruction
    S->>L: PostJournals (instruct)
    L-->>S: LedgerPosted
    S->>X: instruction, with a fixed ID
    X-->>S: confirmation
    S-->>T: SettlementConfirmed
    T->>L: PostJournals (settle)
    L-->>T: LedgerPosted
    T-->>P: TransactionSettled
    P-->>T: PositionUpdated
    R->>R: match five records
    R-->>T: TransactionReconciled
```

More sequences are in [scenarios](scenarios.md).
