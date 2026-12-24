# AI architecture

The assistant explains. It does not decide. Eligibility, approval, settlement and posting work the same with the assistant switched off.

## Overview

```mermaid
flowchart TB
    person([Signed-in person]) -->|question| api[API]
    api --> graph1
    subgraph graph1 [LangGraph]
        direction TB
        sup[Supervisor<br/>plans, may ask for a second round]
        sup --> tr[Transaction]
        sup --> el[Eligibility]
        sup --> doc[Document]
        sup --> rec[Reconciliation]
        sup --> com[Compliance]
        tr & el & doc & rec & com --> con[Consolidate]
        con --> ver[Evidence check<br/>plain code]
        ver --> rev{{Wait for a person}}
    end
    tr & el & doc & rec & com -->|person's own token| mcp[MCP server<br/>16 read-only tools]
    mcp --> svc[Context services<br/>same permission checks as the API]
    svc --> pg[(PostgreSQL + pgvector)]
    con --> gw[AI gateway]
    gw --> off[Offline writer, the default]
    gw -.-> host[Any provider LangChain supports]
```

## Agents

| Agent | Job |
|---|---|
| Supervisor | Picks which specialists to ask, and may send a second round when a finding calls for it |
| Transaction | Where a transaction stands, why, and what comes next |
| Eligibility | Explains the recorded decision. It never makes one |
| Document | Reads agreements and sponsor letters. Finds missing fields and differences from the record |
| Reconciliation | Compares five records and names the likely cause |
| Compliance | Finds the policy that applies and quotes it |

The supervisor and specialists are deterministic code, with no language model in their control flow. A language model, when configured, reads documents and rewrites the consolidated answer. That makes the demonstration repeatable and testable, and it limits what a model can get wrong. The cost is that unusual questions are understood less well than with a model-led planner.

## Retrieval

```mermaid
flowchart LR
    files[11 synthetic policies and fund documents] --> split[Split by section] --> embed[Embed] --> store[(pgvector)]
    q[Question] --> filter[Filter by role, kind and fund, in SQL] --> store --> rank[Rank by similarity and shared words] --> cite[Passages with document, version and section]
    cite --> conf{Confidence}
    conf -->|none| say[Says that it found nothing]
```

Filtering happens before ranking, so text that a person may not see is never a candidate. Investor documents are in a separate table with row-level security.

The default embedding is an offline hash of words and word pairs. It matches wording, not meaning. `EMBEDDINGS` in [knowledge.py](../backend/src/aitp/contexts/assistant/knowledge.py) is the one place to change it, and each stored passage names the model that made it.

## Reading documents

| Step | Done by |
|---|---|
| Hide tax IDs and email addresses, note text that looks like instructions | Code |
| Find the fields and quote the words that show each one | Language model, with the text and a form, and no tools |
| Check that each quote is in the document and contains the value | Code |
| Compare the values with the platform's record | Code |

A value without proof is not used, and the answer asks a person to check it. When a document gives two values for one field, both are reported.

A sponsor's letter can explain a reconciliation break. Code accepts "a fee was deducted" only if the amount due minus the quoted fee equals the figure on the sponsor's register, and "our figure was wrong" only if the letter says that the full amount was received.

Without a model, agreements are read by their labels, such as "Fund name:", and letters are not read. The same happens when a model fails, and the answer says so.

A quote proves that the document says something, not that it is true. A forged document, or one that hides a false statement in ordinary words, passes this check.

## Controls

| Risk | Control |
|---|---|
| Invented figures or records | Every amount, percentage, date and reference in an answer must appear in the evidence. A sentence that fails is removed, and the answer says so |
| Seeing another investor's data | Tools run with the person's own token. Services check it, and row-level security checks again |
| Instructions hidden in documents | Document text is data. It cannot select a tool, add a permission or reach the planner |
| Acting without approval | No tool can write. The graph pauses at a recommendation until a person accepts or rejects it, and acceptance only records that |
| Advice taken for a decision | Every answer is labelled "Advice, not a system decision" |
| Untraceable answers | Question, tools used, evidence, model name and review are stored and audited |
| Provider failure or lock-in | One gateway interface. If a model fails, the offline text is used |
| Personal data sent to a provider | Tax ID and email are masked before any agent sees them. Names, account numbers and the rest of a document remain |

Three things the assistant cannot do by construction: import the messaging module, use the ledger's database role, or call a write endpoint. The first is an import contract checked in CI.

## MCP

The MCP server speaks the current protocol over HTTP and requires a token. The same tools serve the built-in assistant and any other MCP client. Schemas and roles are in [MCP tools](mcp-tools.md).

Write tools were left out on purpose. If they are added, they should create a *proposal* in the existing maker-checker queues, so that a person with a one-time code still performs the action.

## Using a hosted model

```bash
AITP_LLM_MODEL=anthropic:claude-sonnet-5-6
ANTHROPIC_API_KEY=...
```

Claude Sonnet 5.6 is the suggested model. The job is small, one call per question to put verified findings into at most 120 words, so a mid-priced model fits. Any provider supported by LangChain's `init_chat_model` works once its package is added. The Anthropic package is included.

If a call fails, times out, is refused or is cut off, the offline text is used, and the record names the model that really wrote the answer.

### Cost and limits

The gateway records the tokens, time and estimated cost of every call with the question. It refuses a call before making it when a limit could be passed.

| Setting | Default | Meaning |
|---|---|---|
| `AITP_LLM_RUN_LIMIT_USD` | 0.50 | Most that one question may cost. The longest possible reply is counted before each call |
| `AITP_LLM_RUN_LIMIT_SECONDS` | 90 | No new call starts after this. One under way may finish, up to 45 seconds later, or twice that if it is retried |
| `AITP_LLM_DAILY_LIMIT_USD` | 5 | Most for everyone together in a UTC day. Then the assistant answers without a model |
| `AITP_LLM_EFFORT` | medium | How much a Claude model thinks. Other providers ignore it |
| `AITP_LLM_PRICE` | empty | Dollars for a million tokens, as `input,cache write,cache read,output`. Needed for a model whose price is not in the gateway. Without it the dearest listed price is assumed |

The cost is an estimate from published prices. A call that times out may still be billed and is not counted, and questions asked at the same moment can together pass the daily limit slightly. Set a spending limit with the provider as well.

The requests were checked against a local server that answers like the Claude API. The path has not been tested against a live provider.
