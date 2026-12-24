# Governed AI for financial operations

**A working demonstration by Mitra OS Inc: AI agents that investigate, cite their sources and stop for a person, inside a system where mistakes cost money.**

The setting is private fund investing. An investor's order passes through eligibility, funding, approval, settlement and reconciliation, and things go wrong on the way. A team of AI agents explains what happened and suggests what to do. It can never approve, post or release anything.

> **Demonstration only.** All people, funds, cash and settlements are synthetic, and no real institution is connected. Nothing here is investment, legal or tax advice. Read the [disclaimer](DISCLAIMER.md).

![The assistant explains a mismatch between the ledger and a fund sponsor, cites the policy it used, and waits for a person to accept or dismiss its advice](docs/images/assistant.png)

## The AI features

| Feature | What it does |
|---|---|
| **A team of agents** | A LangGraph supervisor works with five specialists: transactions, eligibility, documents, reconciliation and compliance |
| **Investigations led by a model** | With a model configured, the supervisor considers causes, picks the next check and stops when a cause is proven. Code limits what it may open, spend and claim |
| **Document reading with proof** | A model reads agreements and letters in free text and must quote its source. Code checks each quote |
| **Tools through MCP** | 16 read-only tools on a Model Context Protocol server. Other MCP clients can use them too |
| **Search with citations** | Policies and fund documents in pgvector, filtered by permission *before* ranking. Each source shows its document, version and section |
| **Evidence check** | Plain code compares every amount, percentage, date and reference with the evidence, and removes a sentence it cannot support |
| **A person decides** | The agents pause at each recommendation. Accepting it records a view and changes no transaction |
| **Same permissions as the user** | Tools run with the signed-in person's own token, and the database checks again |
| **Resistance to planted instructions** | Text in a document is data. It cannot choose a tool or add a permission |
| **Designed for any model provider** | One gateway with a spending limit. Change provider by configuration. Fixed rules take over if a model fails |
| **A full record** | Question, agents, tools, evidence, model and review are stored and audited |

Every answer can show its work:

![Two agents and two read-only tool calls behind one answer from the fixed rules, with the note that every amount, date and reference was checked](docs/images/assistant-work.png)

### What is live and what is not

By default no language model is called. Planning, tool use, search and the evidence check run as ordinary code, so the demonstration costs nothing, needs no key and gives the same answer each time. The default search matches wording, not meaning.

With a model configured, the model leads the investigation and reads documents, for up to $0.50 a question. The suggested one is Claude Sonnet 5.6: put `AITP_LLM_MODEL=anthropic:claude-sonnet-5-6` and your `ANTHROPIC_API_KEY` in a `.env` file. This route is built and tested with a stand-in for the model. **No live model has been scored yet**, on Claude or any other provider. The fixed rules get 18 of [40 test cases](docs/evaluation.md) right, which is the score to beat. [AI architecture](docs/ai-architecture.md) explains the design and its trade-offs.

![An investigation in progress: four possible causes, two of them ruled out, three numbered pieces of evidence, and the document specialist at work](docs/images/investigation.png)

*The screen of a model-led investigation. For this picture a scripted stand-in played the model, on the real platform.*

## Five main pages

| | |
|---|---|
| **Dashboard.** Where every subscription stands<br>![Dashboard with the count of subscriptions at each step, key figures and weekly commitments](docs/images/dashboard.png) | **Transaction.** One order with its checks, approvals, ledger and audit trail<br>![A reconciled subscription with its timeline, ten eligibility checks, funding, approval and settlement](docs/images/transaction.png) |
| **Reconciliation.** Five records side by side, with the odd one marked<br>![A $250 difference where the fund sponsor disagrees with four other records](docs/images/reconciliation.png) | **Architecture.** The platform explains its own design<br>![Interactive map of the platform with the transaction context selected](docs/images/architecture.png) |

The fifth page is the **Assistant**, shown at the top.

## Run it

You need Docker with Compose and about 6 GB of free memory.

```bash
docker compose up --build --wait
```

Open <http://localhost:3000> and choose a person to sign in as. The API documentation is at <http://localhost:8000/docs>. No paid service or key is needed.

The first start builds the images and loads about 110 synthetic subscriptions through the real workflow. To stop, use `docker compose down`. Add `-v` to erase the data as well.

Behind a proxy that re-signs TLS, set `CA_BUNDLE` and build first with `docker compose -f compose.yaml -f compose.proxy.yaml build`.

## See the AI in three minutes

1. Sign in as **Marcus Bell** and open **Assistant**.
2. Press **Why did BRK-... happen and what should we do?** Open **Show the work** to see the agents and tools.
3. Ask *How many approvals does a $1,000,000 subscription need?* and open the source.
4. Open **Architecture**, then **Assistant tools**, to see every tool and who may use it.

## Try the rest

```bash
docker compose exec api python -m aitp.scenarios                 # six complete stories
docker compose exec worker python -m aitp.partner.sample_files   # good, broken and repeated sponsor files
```

Or sign in as Marcus Bell and press **Run** on the Scenarios screen. The [demonstration script](docs/demo-script.md) takes 15 minutes.

| Sign in as | Role | Try |
|---|---|---|
| Eleanor Whitfield | Investor | Portfolio and a new subscription |
| Priya Nair | Operations analyst | Prepare a subscription, investigate a break |
| Marcus Bell | Operations manager | Approve, retry, run scenarios |
| Helena Ortiz | Compliance officer | Second approval |
| Tomas Lind | Settlement officer | Release an instruction |
| Grace Okafor | Finance controller | Ledger, breaks, adjustments |
| Owen Park | Auditor | Read everything, change nothing |

## The system underneath

An assistant is only as safe as the system it works in. These controls hold with the AI switched off.

- **Money that cannot go wrong quietly.** Double-entry journals that PostgreSQL itself keeps balanced and unchangeable.
- **A closed state machine.** 17 states and 32 transitions, checked in code and in the database.
- **Messages that may arrive twice and count once.** Outbox, inbox, retries, dead letters and replay over Kafka.
- **No one acts alone.** Eight roles, maker-checker, delegation and one-time codes.
- **Five-way reconciliation.** Transaction, ledger, position, bank and sponsor, with explained breaks.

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

## Work with us

This demonstration is part of the Mitra OS Inc platform. The same pattern fits other work where an answer must be traceable and a person must stay in charge: operations support, exception handling, document review and policy questions.

To discuss an AI consulting project, write to **[help@mitraos.ai](mailto:help@mitraos.ai)**.

## Use of this repository

© 2026 Mitra OS Inc. No open-source licence is included, so please ask before you reuse the code. The [disclaimer](DISCLAIMER.md) applies to every use.
