# Known limitations and production readiness

## Assessment

This is a strong reference implementation and not a production system. The core rules, controls and failure handling are real and tested. Integrations, identity, scale and operations are simulated, assumed or absent.

| Area | State | Before production |
|---|---|---|
| Ledger and state machine | Ready for review by finance and audit | Period close, multiple currencies, accounting sign-off |
| Messaging | Sound, tested for repeats and failure | Fault injection, partition and retention sizing, schema registry |
| Eligibility | Explainable and versioned | Real legal rules, rule approval process, live identity checks |
| Settlement and reconciliation | Complete against one simulator | Real partner formats and calendars, signed messages, many-to-one matching |
| Identity | Token checks are real | A real provider, sign-in flow with PKCE, revocation, device binding |
| Data protection | Masking, row-level security, audit chain | Field encryption for tax IDs, retention and erasure rules, audit heads in write-once storage |
| Assistant | Bounded, and tested with a stand-in for the model | A scored run on a live model, a real embedding model, provider agreement, red-team test |
| AWS | Definitions validate | A first deployment, internal TLS, edge firewall, account structure |
| Resilience | Designed | Restore test, regional plan, load test, on-call practice |

## Trade-offs made on purpose

| Choice | Gained | Given up |
|---|---|---|
| Modular monolith | Simple to run and change | Separate releases per context |
| Rules in the database | Safe against any code path | Logic in two places, tied to PostgreSQL |
| Asynchronous steps | Survives slow or absent partners | Screens show progress, not an instant answer |
| Fixed route as the default | Repeatable, testable, free | Less flexible with unusual questions than the model-led route |
| Offline embeddings | No service or cost | Matches words, not meaning |
| Simulated identity | A quick demonstration as nine people | Browser sign-in is not shown |
| Reads across contexts as function calls | Simple and consistent | Work to do when a context is split |

## Known limits in this version

**Domain**
- US dollars only. Amounts are exact decimals, and accounts carry a currency, but there is no exchange.
- Subscriptions, capital calls and distributions exist. Redemptions, transfers between investors and fund fees do not.
- Business days skip weekends but not holidays.
- Schedule K-1 records are synthetic text files, not tax forms.

**Platform**
- One worker is assumed. Listeners share work safely, but timers and reconciliation would run in each worker.
- Outbox, inbox and audit tables grow without archiving.
- Investigations run inside the API process. Restarting it ends them, and the person has to ask again.
- Scenario progress is kept in the API's memory, so restarting the API forgets it. The transactions remain.
- The sponsor simulator also keeps its book in memory. After it restarts, statement lines already received remain in the platform.
- Idempotency keys do not expire.
- Uploads accept text and simple PDF files. There is no virus scan and no image recognition.
- The mobile experience is a responsive web app. There are no native iOS or Android apps.
- The interface is in English. Dates and numbers follow the browser's formatting functions, but text is not yet in translation files.
- There is no voice interface.

**Assistant**
- The evidence check covers amounts, percentages, dates, references and causes. It does not judge whether other reasoning is sound.
- No live model has led an investigation yet. The limits are tested with scripted replies, and the requests against a local server that answers like the Claude API.
- Every provider that LangChain supports should work, but only Claude's request format is tested.
- The lead answers in the language of the question. The evidence check reads English months and amounts written like $1,234.00.

## Suggested order of work

1. Real identity provider, field encryption, and audit heads in write-once storage.
2. One real sponsor format through the file channel, with holidays and signed files.
3. Load test at ten times the expected volume, and a restore test.
4. Finance and legal review of the ledger and rules.
5. A scored run of a live model on the evaluation set, then a real embedding.
