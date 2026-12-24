# Fifteen-minute demonstration

For architecture, operations, risk and engineering audiences. No specialist knowledge of private funds is needed. The thread to hold: **controls that hold even when code, people, partners or AI get it wrong.**

## Before you start

```bash
docker compose up --build --wait     # allow several minutes the first time
docker compose exec api python -m aitp.scenarios 5     # leaves a fresh, solved example
```

Open <http://localhost:3000>. Sign in as **Marcus Bell**. Set the browser to 110%. Keep a second tab on **Architecture**.

If a live step fails, open **Scenarios** and run the matching one. If the platform will not start, use the presentation and the diagrams in this folder.

## Script

| Time | Show | Say |
|---|---|---|
| **0:00** | Dashboard | "Private fund subscriptions take days, cross several companies and still run on email in many firms. This takes one from order to reconciled position. Everything here is synthetic." |
| **1:00** | **Architecture** | "Twelve contexts, one deployable. I chose a modular monolith because nothing yet justifies paying for a network between them. The boundaries are enforced in the build, so splitting stays possible. The ledger would go first, for audit reasons and not for scale." |
| **2:30** | Switch to **Priya Nair**. **Products**, Nettlemark Growth Partners IV, **Start a subscription**, Larkspur Endowment, $100,000 | "A $100,000 commitment moves $25,000 today. The rest is a promise. Mixing the two is a classic error, so the ledger and the position keep them apart." |
| **3:30** | The transaction page as it moves to approval | "Ten rules ran, each with its reason. Cash is reserved in the ledger. Priya has no Approve button, and the API would refuse her as well." |
| **4:30** | Switch to **Marcus Bell**, approve with the code. Switch to **Tomas Lind**, release it | "Three people, and a one-time code for each decision that matters. Settlement is asynchronous because a real sponsor may take days." |
| **6:00** | Switch to **Grace Okafor**. Tabs **Ledger**, then **Audit** | "Journals cannot change, even for the database owner. Corrections are new entries. The audit records form a hash chain, and this page has just checked it." |
| **7:15** | **Scenarios**, run **4, Duplicate settlement event** | "Kafka delivers at least once. Three layers stop a double posting: the inbox, the state, and a unique key in the ledger." |
| **8:45** | **Scenarios**, run **5, Reconciliation mismatch** | "Four records agree and the sponsor is $250 short. The assistant gathers the evidence, cites the policy and suggests. A person proposes and a different person approves." |
| **10:15** | Switch to **Marcus Bell**. **Assistant**, ask about the exception from the dashboard | "The assistant uses the permissions of whoever asks. Its tools only read. Plain code checks every figure against the evidence and removes what it cannot support. It runs without a model provider, and one setting adds one." |
| **11:45** | **Operations** | "Queue age, failed messages and a control report that recomputes every balance." |
| **12:30** | Presentation, readiness slide | "What is missing: a real identity provider, load and recovery tests, and real partner formats. I would do identity and one real partner first." |
| **13:30** | Stop and ask | "Where would this meet the most resistance in your environment?" |

## Questions to expect

**Why not microservices?** One team, no measured load, and money that must stay consistent. I would split on a signal: a different audit boundary, a different load curve or a second team. [ADR 1](adr/0001-modular-monolith.md).

**What happens if Kafka is down?** Orders are accepted, and messages wait in the outbox. Nothing is lost, and the queue age alert fires.

**How do you know nothing posts twice?** I assume it will be delivered twice. The ledger has a unique key on reference and purpose, with a content hash. Scenario 4 shows it.

**Can someone with database access change a journal?** Not with ordinary rights. An owner could drop a trigger, and the hash chain would show altered audit records. Production should also copy chain heads to write-once storage.

**Why should compliance accept the AI?** It cannot act, it sees only what the person sees, each answer shows its sources, and removing it changes nothing in the core.

**How would you move from a legacy platform?** Start with one product. Run in parallel, compare through the reconciliation engine, then move products one at a time. The canonical statement format is the seam.

**What would break first under load?** Row locks on the bank account in the ledger. I would split it into parts that are summed. I have not load tested this, so I would measure before changing it.

**How would teams be organised?** One platform team owns the shared messaging, audit and security code. Domain teams own contexts end to end. The message contracts are the agreement between them.

**What did you decide not to build?** Redemptions, multiple currencies, a real sign-in and AI that writes. Each is in [limitations](limitations.md) with the reason.
