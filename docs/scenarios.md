# Scenarios

Six scenarios run through the real API, Kafka and the sponsor simulator, signed in as the people who would do each step. Run them on the **Scenarios** screen, or all at once:

```bash
docker compose exec api python -m aitp.scenarios
```

Each prints its steps and checks, and the command fails if any check fails.

## 1. Successful subscription

A $100,000 private equity commitment, 25% called, goes from draft to reconciled. The sequence is in [transaction lifecycle](transaction-lifecycle.md#the-happy-path).

## 2. Eligibility rejection

```mermaid
sequenceDiagram
    actor Analyst
    participant T as Transaction
    participant E as Eligibility
    Analyst->>T: submit
    T->>E: EvaluateEligibility
    E->>E: evaluate ten rules, store results and inputs
    E-->>T: EligibilityRejected, with the failed rules
    T->>T: ELIGIBILITY_REJECTED
    Note over T: No cash reserved. No approval opened.
    Analyst->>T: close, with a reason
    T->>T: REJECTED
```

## 3. Insufficient cash

```mermaid
sequenceDiagram
    participant T as Transaction
    participant F as Funding
    participant L as Ledger
    participant O as Operations
    T->>F: ReserveFunds $25,000
    F->>L: PostJournals (reserve)
    L->>L: account would fall below zero
    L-->>F: LedgerRejected, short by $15,000
    F-->>T: FundingFailed
    T->>T: EXCEPTION
    T->>O: alert
    Note over L: Nothing was posted
```

## 4. Duplicate settlement event

```mermaid
sequenceDiagram
    participant X as Sponsor (simulated)
    participant S as Settlement
    participant T as Transaction
    participant L as Ledger
    X-->>S: confirmation
    S-->>T: SettlementConfirmed (message A)
    T->>L: PostJournals (settle)
    L-->>T: LedgerPosted
    X-->>S: the same confirmation again
    S->>S: already confirmed, counted only
    Note over T: message A is delivered again
    T->>T: inbox knows message A, ignored
    Note over L: Still one settlement journal
```

## 5. Reconciliation mismatch

```mermaid
sequenceDiagram
    participant R as Reconciliation
    actor Analyst
    participant AI as Assistant
    actor Controller as Finance controller
    R->>R: sponsor says $24,750, four records say $25,000
    R->>R: open a break, transaction to EXCEPTION
    Analyst->>AI: why does this not match?
    AI->>AI: read five records and the policy
    AI-->>Analyst: likely cause, evidence, sources, suggestion
    Analyst->>R: propose a resolution
    Controller->>R: approve, with one-time code
    R-->>R: record the corrected line, match again
    Note over AI: The assistant changed nothing
```

## 6. Document intelligence

```mermaid
sequenceDiagram
    actor Analyst
    participant D as Documents
    participant AI as Assistant
    Analyst->>D: upload an incomplete agreement
    D->>D: store version and hash, read the fields
    Analyst->>AI: what is missing?
    AI->>D: read fields as the analyst
    AI->>AI: search policies for the requirement
    AI-->>Analyst: missing fields, differences, cited rules
```

## Batch files

The sponsor's statement can also arrive as files with a manifest. This drops six: two good, one with a bad row, one altered after its manifest was made, one with a wrong total and one sent twice.

```bash
docker compose exec worker python -m aitp.partner.sample_files
```

Results appear in **Reconciliation**, under **Files**, within a few seconds.
