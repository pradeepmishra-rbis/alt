# Threat model

Scope: the platform as it runs in the containers of this repository, plus the AWS definitions. Method: STRIDE over the trust boundaries below. Ratings are judgements for discussion, not measurements.

```mermaid
flowchart LR
    subgraph u [Untrusted]
        browser([Browser])
        sponsor([Sponsor])
        files([Batch files and documents])
        model([Hosted model, optional])
    end
    subgraph t [Trusted application]
        web[Web app] --> api[API]
        worker[Worker]
        mcp[MCP server]
    end
    subgraph d [Data]
        pg[(PostgreSQL)]
        kafka[[Kafka]]
    end
    browser -->|1| web
    sponsor -->|2| api
    files -->|3| worker
    files -->|3| api
    model <-->|4| api
    api -->|5| pg
    worker -->|5| pg
    worker <-->|6| kafka
```

| # | Threat | Type | Before | Controls | After |
|---|---|---|---|---|---|
| T1 | Another site makes a signed-in person's browser send a write | Spoofing | High | Strict cookie, same-site check, content policy | Low |
| T2 | An investor asks for another investor's records | Disclosure | High | Ownership check, row-level security, one investor per token | Low |
| T3 | One employee prepares, approves and releases a payment | Elevation | High | Separate people and roles, one-time code | Low. Two people acting together remain possible |
| T4 | A forged sponsor confirmation settles an unpaid instruction | Spoofing | High | Partner token, instruction must exist and be sent, amount compared, bank and sponsor statements matched later | Medium. Signed messages would lower it |
| T5 | A repeated confirmation posts twice | Tampering | High | Inbox, state check, unique journal key | Low |
| T6 | A developer or a bug writes an unbalanced journal | Tampering | High | Database trigger, separate ledger role | Low |
| T7 | A database administrator changes history | Tampering, repudiation | High | Append-only triggers, hash chain | Medium. An owner can drop a trigger. Copies of the chain heads should go to write-once storage |
| T8 | A file is altered or cut short on the way | Tampering | Medium | Checksum, count and total against the manifest | Low. Medium if the sender's manifest is replaced too |
| T9 | A document contains instructions for the assistant | Elevation | High | Read-only tools. A reader without tools, whose quotes are checked. The lead never sees the text, and a document cannot add records to the case. Evidence check | Low. With a model on, a quote could still steer which record of the same case is checked next |
| T10 | The assistant states a wrong figure | Integrity | High | Each figure checked against the source its claim names, causes need proof, citations, advice label | Low for figures and causes. Medium for a model's reasoning without figures |
| T11 | Personal data reaches a model provider | Disclosure | High | Off by default. Tax ID and email masked. Names, account numbers and document text are not | Medium when on. Needs a provider agreement |
| T12 | A stolen token is replayed | Spoofing | Medium | Cookie not readable by scripts, 30-minute life, one-time code for high-risk actions | Medium. Tokens are not bound to a device or revocable early |
| T13 | Someone floods the API | Denial | Medium | Limits per token and address, size limits | Medium. Needs an edge firewall in public use |
| T14 | A poisoned message blocks a queue | Denial | Medium | Five attempts, then a dead letter | Low |
| T15 | A vulnerable or malicious dependency | Tampering | Medium | Lock files, audits, pinned actions | Medium. No image signing or package mirror |
| T16 | The demonstration sign-in is exposed | Spoofing | High | Local ports only, AWS access list that refuses the whole internet, strict production mode | Low |
