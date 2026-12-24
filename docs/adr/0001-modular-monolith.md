# ADR 1: Start as a modular monolith

**Status:** accepted

## Context

The domain has twelve contexts, one team and no measured load. Clear boundaries matter from the start. Separate services would add cost with no current gain.

## Decision

Build one backend image with a module and a PostgreSQL schema for each context. Contexts change each other only through messages, and read each other through service functions. An import checker in CI enforces both. The same image runs as API, worker and MCP server, so these already scale separately.

## Consequences

- One deployment, one migration path, and stack traces that show the whole call.
- A context cannot be deployed on its own yet, so every release tests and ships all of them.
- Reads across contexts are function calls. Splitting a context later means replacing those reads with an API or a copied read model. Writes already work over Kafka.

## When to split

| Signal | First candidate |
|---|---|
| Needs a different change-control or audit boundary | Ledger. It already has its own database role and one command as its entrance |
| Scales on a different curve | Assistant |
| Many partners with different formats and hours | Settlement and the partner adapters |
| A second team owns it | Whichever they own |

## Alternatives

Microservices from the start would add network failure, versioning and tracing work to every feature before any benefit. A monolith without boundaries would be faster for a month and expensive to split.
