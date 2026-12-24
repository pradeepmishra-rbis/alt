# ADR 7: Search in PostgreSQL with an offline embedding

**Status:** accepted

## Decision

Store passages and vectors in PostgreSQL with pgvector, and filter by role inside the query. Use a deterministic hash embedding by default, combined with word overlap.

## Consequences

- Permissions, backups and transactions cover the search index as well. There is no second store to keep in step.
- It works offline and at no cost. It matches words, not meaning: a question about "getting my money out early" will not find a passage about "redemption".
- A better embedding is one class and a reload. A dedicated vector database is worth considering at millions of passages.
