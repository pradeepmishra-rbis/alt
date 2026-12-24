# ADR 2: Keep the ledger in PostgreSQL and let the database enforce it

**Status:** accepted

## Context

A ledger must balance and must never change, even when application code is wrong.

## Decision

Store journals in PostgreSQL. A deferred trigger checks that each journal balances at commit. Other triggers refuse update, delete and truncate. A check constraint stops accounts from going below their floor. Only the `aitp_ledger` role may insert.

## Consequences

- The rules hold against any code path, script or migration.
- Balances are updated under row locks. A very busy account, such as the bank account, becomes the limit. The remedy is to split that account into parts that are summed.
- Rules live in two places. A test compares the state list in the database with the code.

## Alternatives

An event-sourced ledger gives the same history at the cost of rebuilding balances and explaining projections to auditors. A dedicated ledger database gives speed that this volume does not need.
