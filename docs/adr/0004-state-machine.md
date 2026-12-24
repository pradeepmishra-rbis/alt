# ADR 4: One closed list of transitions, held twice

**Status:** accepted

## Decision

All transitions are data in one file. Each names its trigger, who may ask, and for exceptions where the transaction must have come from. The API offers actions, never a state field. PostgreSQL holds the allowed pairs and refuses others.

`EXCEPTION` remembers its origin. Retry returns there, so a transaction that failed at settlement cannot restart at approval.

## Consequences

- Reviewers can check the policy without reading handlers, and the documentation is generated from it.
- A new transition needs a migration as well as code. That is intended.
