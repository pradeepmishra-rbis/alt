# Testing strategy

## Approach

Rules are tested as plain functions. Everything about money, state, permissions or repeats is tested against a real PostgreSQL, because the database enforces part of it. Nothing in the core is mocked except the clock, the sponsor's network and the identity provider's key download.

| Level | Where | Covers |
|---|---|---|
| Unit | `test_eligibility.py`, `test_state_machine.py`, `test_settings.py`, `web/tests` | Each rule at and around its limit, the closed state machine, start-up rules, formatting |
| Domain | `test_ledger.py`, `test_workflow.py`, `test_reconciliation.py` | Posting, reversal, funding, approval tiers, partial settlement, breaks, batch files |
| Messaging | `test_messaging.py` | Outbox, inbox, retries, dead letters, replay |
| API | `test_api.py` | Tokens, roles, ownership, one-time codes, idempotency, limits, errors |
| AI | `test_assistant.py`, `test_gateway.py` | Model limits and cost, retrieval, permissions, planted instructions, invented figures, the pause for a person, MCP over HTTP |
| Investigation | `test_investigation.py` | Case limits, turns and checks, sources, proof of a cause, handover to the fixed rules, live steps |
| Document reading | `test_reading.py` | Quote checks, arithmetic on letters, hidden personal data, fallback |
| Evaluation | `tests/evaluation` | 40 cases with known answers, scored; see [the results](evaluation.md) |
| Scenarios | `python -m aitp.scenarios` | Six complete stories through API, Kafka and simulators |
| Browser | `web/e2e` | Four people settling one order, the assistant, a phone-size pass over eleven screens |

## The invariants that matter most

| Invariant | Tested in |
|---|---|
| Every journal balances | `test_ledger.py`, including random journals and direct SQL |
| Posted journals never change | `test_ledger.py`, as the owner of the database |
| A repeated event posts nothing | `test_messaging.py`, `test_workflow.py`, scenario 4 |
| Only listed transitions can happen | `test_state_machine.py`, every pair of states |
| An ineligible investor cannot settle | `test_workflow.py`, scenario 2 |
| A preparer cannot approve | `test_workflow.py`, `test_api.py` |
| An investor sees only their own data | `test_api.py`, `test_assistant.py` |
| The assistant cannot change anything | `test_assistant.py`, and an import contract |

## Running them

```bash
cd backend && uv sync --all-extras
docker run -d --name aitp-test-db -p 5432:5432 -e POSTGRES_PASSWORD=postgres pgvector/pgvector:pg17
uv run pytest -n 4
uv run mypy src && uv run lint-imports && uv run ruff check .

cd ../web && npm ci && npm test && npm run typecheck && npm run lint
npx playwright install chromium && npm run e2e     # needs the platform running
```

## Latest results

Run on December 24, 2026, in a Linux container with four processors, from empty volumes.

| Check | Result |
|---|---|
| `docker compose up --wait` with images already built | Everything healthy after 82 seconds, including loading 113 subscriptions |
| Backend tests | 143 passed, 0 failed, 0 skipped |
| Scenarios in the containers | 6 of 6 passed |
| Browser tests against the containers | 6 of 6 passed, 22 seconds |
| Web unit tests | 8 passed |
| Types, linting and import contracts | No problems. 18 contracts kept |
| `pip-audit` and `npm audit` | No known vulnerabilities |
| Terraform | `fmt` and `validate` pass. No plan or apply was run |
| Diagrams in this folder | All 18 render |

## Not covered

Load and soak tests, recovery from backup, fault injection in Kafka or PostgreSQL, a security test by outsiders, screen-reader testing with people, and a live language model.
