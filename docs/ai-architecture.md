# AI architecture

The assistant explains. It does not decide. Eligibility, approval, settlement and posting work the same with the assistant switched off.

## Two routes to an answer

| | With a language model | Without one |
|---|---|---|
| **Who chooses the checks** | The model, one step at a time | Fixed rules, from words in the question |
| **Who reads documents** | The model, and code checks each quote | Patterns that look for labels |
| **Who writes the answer** | The model, claim by claim with sources | Code, from the findings |
| **Who decides what may be opened, what is proven, and what happens next** | Code and people | Code and people |
| **Cost** | Up to $0.50 a question | None |

The second route is the default. It also takes over when the model fails, and the answer says so.

```mermaid
flowchart TB
    person([Signed-in person]) -->|question| api[API]
    api -->|a model is configured| lead
    api -->|no model| fixed[Fixed route<br/>same specialists, chosen by rules]
    subgraph loop [Investigation in LangGraph]
        direction TB
        lead[Lead investigator<br/>language model] -->|asks for checks| gate[Case limits<br/>plain code]
        gate --> team[Five specialists and<br/>read-only tools]
        team -->|numbered sources| lead
        lead -->|report| check[Evidence check<br/>plain code]
        check --> rev{{Wait for a person}}
    end
    lead -.->|model fails| fixed
    fixed --> check2[Evidence check] --> rev2{{Wait for a person}}
    team & fixed -->|person's own token| mcp[MCP server<br/>16 read-only tools]
    mcp --> svc[Context services<br/>same permission checks as the API]
    svc --> pg[(PostgreSQL + pgvector)]
    lead --> gw[AI gateway<br/>cost, limits, any provider]
    team -->|document reader| gw
```

## Agents

| Agent | Job |
|---|---|
| Supervisor | Leads the investigation: considers causes, chooses checks, writes the report |
| Transaction | Where a transaction stands, why, and what comes next |
| Eligibility | Explains the recorded decision. It never makes one |
| Document | Reads agreements and sponsor letters. Finds missing fields and differences from the record |
| Reconciliation | Compares five records and names the likely cause |
| Compliance | Finds the policy that applies and quotes it |

The specialists are the same in both routes. They are deterministic code, except that the document specialist uses a model to read. Recommendations come only from the specialists, so the lead cannot invent an action.

## Watching an investigation

A question is answered in the background, and the screen follows it: the causes under consideration, the specialist at work and each piece of evidence as it arrives. The steps are stored with the question, so a reload loses nothing. The list of causes passes the evidence check before it is shown: a cause that no record proves yet stays "still open", whatever the model says.

One person can have three questions running. If the server stops, the question is shown as failed after five minutes and nothing has changed.

## Limits on the lead

| Limit | How code enforces it |
|---|---|
| Only this case | A reference or ID may be used only if the question or an earlier *record* names it. Names found in a document do not count. A refused call is logged |
| Only the person's rights | The lead is offered the tools that the person's role allows, and each call carries that person's token |
| No raw documents | The lead gets the fields and quotes that passed the check, never the text |
| 8 turns, 12 checks, 90 seconds, $0.50 | At a limit the investigation stops and shows what it found, marked as incomplete |
| Claims need sources | Each amount, percentage, date and reference must be in a source that the claim itself names. Otherwise the claim is removed and the answer says so |
| Causes need proof | A cause is reported only if a specialist or a record shows it. Otherwise the answer says that the cause is not established |

What this does not catch: a claim without figures that misreads its source, or an investigation that missed a check. That is why the answer is advice, its sources are shown, and a person decides.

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
| Invented figures or records | Every amount, percentage, date and reference must appear in the evidence, and for a model in the source that the claim names. What fails is removed, and the answer says so |
| Seeing another investor's data | Tools run with the person's own token. Services check it, and row-level security checks again |
| Instructions hidden in documents | The reader has no tools. Its output is checked, and only fields and quotes reach the lead. A document cannot add a record to the case. A short quote could still influence which check comes next |
| Acting without approval | No tool can write. The graph pauses at a recommendation until a person accepts or rejects it, and acceptance only records that |
| Advice taken for a decision | Every answer is labelled "Advice, not a system decision" |
| Untraceable answers | Question, tools used, evidence, model name and review are stored and audited |
| Provider failure or lock-in | One gateway interface. If a model fails, the fixed route answers |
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

Claude Sonnet 5.6 is the suggested model, because it is a mid-priced model made for work with tools. Whether a dearer one is worth its price here has not been measured. The [evaluation](evaluation.md) is ready to do that. Any provider supported by LangChain's `init_chat_model` works once its package is added. The Anthropic package is included.

If a call fails, times out, is refused or is cut off, the fixed route answers. The record names who really wrote the answer.

### Cost and limits

The gateway records the tokens, time and estimated cost of every call with the question. It refuses a call before making it when a limit could be passed.

| Setting | Default | Meaning |
|---|---|---|
| `AITP_LLM_RUN_LIMIT_USD` | 0.50 | Most that one question may cost. The longest possible reply is counted before each call |
| `AITP_LLM_RUN_LIMIT_SECONDS` | 90 | No new call starts after this. One under way may finish, up to 45 seconds later, or twice that if it is retried |
| `AITP_LLM_DAILY_LIMIT_USD` | 5 | Most for everyone together in a UTC day. Then the assistant answers without a model |
| `AITP_LLM_EFFORT` | medium | How much a Claude model thinks. Other providers ignore it |
| `AITP_LLM_PRICE` | empty | Dollars for a million tokens, as `input,cache write,cache read,output`. Needed for a model whose price is not in the gateway. Without it the dearest listed price is assumed |

The cost is an estimate from published prices. A call that times out may still be billed and is not counted, and two questions that start at the same instant could together pass the daily limit. A running question counts with the most that it may cost. Set a spending limit with the provider as well.

The requests were checked against a local server that answers like the Claude API. The path has not been tested against a live provider.
