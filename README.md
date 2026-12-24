# Alternative Investment Transaction Platform

A demonstration of how to take a private fund subscription from order to reconciled position, with controls that hold when code, people, partners or AI get it wrong.

**This is not a brokerage system.** All people, funds, cash and settlements are synthetic. No real institution is connected.

## Start

You need Docker with Compose and about 6 GB of free memory.

```bash
docker compose up --build --wait
```

Open <http://localhost:3000> and choose a person to sign in as. The API documentation is at <http://localhost:8000/docs>. No paid service or key is needed.

The first start builds the images and loads about 110 synthetic subscriptions through the real workflow. To stop, use `docker compose down`. Add `-v` to erase the data as well.

Behind a proxy that re-signs TLS, set `CA_BUNDLE` and build first with `docker compose -f compose.yaml -f compose.proxy.yaml build`.

## See it work

```bash
docker compose exec api python -m aitp.scenarios                 # six complete stories
docker compose exec worker python -m aitp.partner.sample_files   # good, broken and repeated sponsor files
```

Or press **Run** on the Scenarios screen. The [demonstration script](docs/demo-script.md) takes 15 minutes.

| Sign in as | Role | Try |
|---|---|---|
| Eleanor Whitfield | Investor | Portfolio and a new subscription |
| Priya Nair | Operations analyst | Prepare a subscription, investigate a break |
| Marcus Bell | Operations manager | Approve, retry, run scenarios |
| Helena Ortiz | Compliance officer | Second approval |
| Tomas Lind | Settlement officer | Release an instruction |
| Grace Okafor | Finance controller | Ledger, breaks, adjustments |
| Owen Park | Auditor | Read everything, change nothing |

## What it shows

- **Money that cannot go wrong quietly.** Double-entry journals that PostgreSQL itself keeps balanced and unchangeable.
- **A closed state machine.** 17 states and 32 transitions, checked in code and in the database.
- **Messages that may arrive twice and count once.** Outbox, inbox, retries, dead letters and replay over Kafka.
- **No one acts alone.** Eight roles, maker-checker, delegation and one-time codes.
- **Five-way reconciliation.** Transaction, ledger, position, bank and sponsor, with explained breaks.
- **An assistant that reads and cites.** Six LangGraph agents, 14 read-only MCP tools, pgvector search and an evidence check. It works offline, and any provider can be added by configuration.

## Layout

```
backend/src/aitp/contexts   twelve bounded contexts
backend/src/aitp/platform   messaging, audit, security, telemetry
backend/src/aitp/partner    sponsor adapter and batch files
web/                        Next.js application
deploy/                     Terraform for AWS (never applied) and monitoring rules
docs/                       architecture, decisions, threat model, demo script
```

Start reading at the [documentation index](docs/README.md). What is missing for production is in [limitations](docs/limitations.md).
