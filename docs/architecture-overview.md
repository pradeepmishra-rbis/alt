# Architecture overview

This platform takes a private fund subscription from order to reconciled position. It exists to show how such a system should be designed. All people, funds, cash and settlements are synthetic, and no real institution is connected.

## The shape in one paragraph

The platform is a **modular monolith**: one backend image that runs as an API process, a worker process and an MCP server. Inside it, twelve bounded contexts each own a PostgreSQL schema. They change each other's state only through commands and events, carried by an outbox table and Kafka. A transaction workflow coordinates them. PostgreSQL itself enforces the financial rules, so a coding mistake cannot unbalance the ledger or skip a state. The AI assistant reads through the same permissions as the person asking and cannot change anything.

## System context

```mermaid
flowchart LR
    investor([Investor])
    staff([Operations, compliance,<br/>settlement, finance, audit])
    aitp[["AITP<br/>Subscription, ledger, positions,<br/>reconciliation, assistant"]]
    idp["Identity provider<br/>(simulated, OIDC tokens)"]
    sponsor["Fund sponsor and transfer agent<br/>(simulated)"]
    bank["Bank statement feed<br/>(simulated)"]
    llm["Language model provider<br/>(optional, off by default)"]

    investor -->|subscribes, follows progress| aitp
    staff -->|approves, settles, reconciles| aitp
    aitp -->|verifies tokens with published keys| idp
    aitp <-->|instructions and confirmations| sponsor
    sponsor -->|statement files with manifests| aitp
    bank -->|statement lines| aitp
    aitp -.->|masked evidence only| llm
```

The bank feed, custodian and transfer agent roles are played by the sponsor simulator.

## Containers

```mermaid
flowchart TB
    browser([Browser])
    subgraph edge [Public]
        web["Web app<br/>Next.js. Holds the token in an httpOnly cookie"]
    end
    subgraph backend ["One backend image, three processes"]
        api["API<br/>FastAPI"]
        worker["Worker<br/>outbox relay, one listener per context,<br/>timers, batch files, reconciliation"]
        mcp["MCP server<br/>14 read-only tools"]
    end
    subgraph data [Private data]
        pg[("PostgreSQL + pgvector<br/>system of record")]
        kafka[["Kafka API (Redpanda)<br/>commands, events, dead letters"]]
        redis[("Redis<br/>rate-limit counters")]
    end
    subgraph sims [Simulators]
        idp["Identity provider"]
        sponsor["Sponsor"]
    end

    browser --> web --> api
    api --> pg
    api --> redis
    api -->|assistant, with the user's token| mcp --> pg
    worker <--> kafka
    worker --> pg
    worker --> sponsor -->|confirmation| api
    web --> idp
    api -.keys.-> idp
```

If Kafka stops, orders are still accepted: the outbox holds their messages until it returns. If Redis stops, each API process counts requests by itself. If the language model stops, the assistant uses its deterministic text. PostgreSQL is the one dependency the core cannot work without.

## Contexts and how they relate

| Context | Owns | Changes only when |
|---|---|---|
| Transaction | The subscription, its state and its history | A person asks for a named action, or an event arrives |
| Eligibility | Decisions by ten written rules | It receives `EvaluateEligibility` |
| Funding | Cash reservations | It receives `ReserveFunds` |
| Approval | Requests, decisions, delegations | It receives `RequestApproval`, or an approver decides |
| Settlement | Instructions and sponsor replies | It receives `SendSettlementInstruction`, or a reply arrives |
| Ledger | Accounts, journals, adjustments | It receives `PostJournals` |
| Position | Commitment, called, funded, units | A subscription settles, or a call or distribution is recorded |
| Reconciliation | External records, matches, breaks | A run finds a difference, or a person resolves one |
| Investor, Product, Document | Reference data and files | A person edits it |
| Assistant | Questions, answers, search index | A person asks |

A context may read another through its `service` module and never through its tables. The rule is checked in CI by 18 import contracts ([pyproject.toml](../backend/pyproject.toml)).

## Quality goals and how each is met

| Goal | Mechanism | Evidence |
|---|---|---|
| Money is never lost or created | Deferred balance trigger, append-only journals, non-negative accounts | `tests/test_ledger.py` |
| Nothing happens twice | Idempotency keys, inbox, and one journal per reference and purpose | `tests/test_messaging.py`, scenario 4 |
| No one acts alone | Maker-checker, separate roles, one-time code | `tests/test_workflow.py`, `tests/test_api.py` |
| Every decision can be explained | Stored rule results and inputs, hash-chained audit | Any transaction's Audit tab |
| AI cannot cause harm | Read-only tools, user's own permissions, evidence check | `tests/test_assistant.py` |
| The system can be split later | Schema per context, message contracts, import rules | [ADR 1](adr/0001-modular-monolith.md) |

## Technology

Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL 17 with pgvector, Redis, Kafka API through Redpanda, LangChain, LangGraph and the MCP Python SDK. The web app uses Next.js, TypeScript, Tailwind CSS, shadcn-style components and Recharts. Exact versions are locked in `backend/uv.lock` and `web/package-lock.json`.
