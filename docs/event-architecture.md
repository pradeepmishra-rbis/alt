# Events and messaging

## Why both an outbox and an inbox

Writing to a database and to Kafka cannot be one atomic step. The outbox removes that problem: a change and its messages are stored in one database transaction, and a relay publishes them afterwards. The relay may publish twice after a crash, so each consumer keeps an inbox and ignores a message ID it has already handled.

```mermaid
flowchart LR
    subgraph tx1 [One database transaction]
        change[Business change] --- outbox[(Outbox row)]
    end
    outbox --> relay[Relay] --> topic[[Kafka topic<br/>keyed by transaction]]
    topic --> listener[Listener]
    subgraph tx2 [One database transaction]
        inbox[(Inbox row)] --- handler[Handler's change] --- next[(New outbox rows)]
    end
    listener --> tx2
    listener -->|fails five times| dead[(Dead letter)]
    dead -->|a person replays it| listener
```

A Kafka offset is committed only after the database transaction. The result is at-least-once delivery with effects that happen once.

## Topics

| Topic | Carries | Key |
|---|---|---|
| `aitp.commands.v1` | Requests to one context, such as `ReserveFunds` | Transaction ID |
| `aitp.events.v1` | Facts, such as `FundingReserved` | Transaction ID |
| `aitp.dead-letters.v1` | Notice that a message failed every retry | Transaction ID |

The key keeps one transaction's messages in order. Each context has its own consumer group, so a slow context does not hold up the others.

## Envelope

| Field | Purpose |
|---|---|
| `event_id` | Lets a consumer recognise a repeat |
| `event_type`, `kind`, `schema_version` | Select the contract that validates the payload |
| `correlation_id` | One value for a transaction's whole life, found in logs, audit and journals |
| `causation_id` | The message that led to this one |
| `transaction_id`, `aggregate_id` | What it is about |
| `occurred_at` | When the fact became true |
| `headers` | Trace context, so one trace crosses processes |

## Commands and events

Commands: `EvaluateEligibility`, `ReserveFunds`, `RequestApproval`, `PostJournals`, `SendSettlementInstruction`.

Events: `InvestorCreated`, `InvestmentProductCreated`, `SubscriptionSubmitted`, `EligibilityValidated`, `EligibilityRejected`, `FundingReserved`, `FundingFailed`, `ApprovalRequested`, `TransactionApproved`, `TransactionRejected`, `SettlementInitiated`, `SettlementConfirmed`, `SettlementFailed`, `LedgerPosted`, `LedgerRejected`, `TransactionSettled`, `PositionUpdated`, `TransactionReconciled`, `ReconciliationCompleted`, `ReconciliationExceptionRaised`, `ProcessingFailed`.

Contracts are the Pydantic models in [events.py](../backend/src/aitp/platform/events.py). A breaking change gets a new `schema_version` and both versions are read until old messages are gone.

## Three layers against double posting

1. The inbox ignores a repeated message ID.
2. The transaction ignores a confirmation when it is already settled, even under a new message ID.
3. The ledger allows one journal per reference and purpose. The same content again answers "already posted". Different content under the same key is refused.

Run scenario 4, or press **Redeliver** on the Operations screen, to see it.

## When a message keeps failing

A handler gets five attempts with growing pauses. After that the message is stored as a dead letter, `ProcessingFailed` moves the transaction to an exception, and an operations manager can replay it. If the database itself is down, the offset is not committed and the listener waits.

## Coordination

The transaction context is the coordinator of a saga: it sends commands and reacts to answers. A coordinator was chosen over free choreography because an auditor must be able to see the whole process in one place ([ADR 3](adr/0003-outbox-kafka-saga.md)).
