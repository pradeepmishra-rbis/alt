# Domain model

## Words used here

- **Commitment**: the total an investor promises to a fund.
- **Capital call**: a part of the commitment that the sponsor asks for. Private equity funds here call 25% at subscription.
- **Funded**: cash that has reached the fund.
- **Unfunded**: commitment that has not been called yet.
- **Break**: a difference between two records that should agree.
- **Maker and checker**: the person who prepares an action and the different person who approves it.

A $100,000 commitment with a 25% first call moves $25,000 of cash. The other $75,000 is a promise, so it appears in the position and never in the cash ledger.

## Aggregates

```mermaid
classDiagram
    direction LR
    class Investor { legal_name; kind; risk_class; accredited; qualified_purchaser; kyc_status }
    class InvestorAccount { number; status }
    class Fund { code; asset_class; minimum; initial_call_pct; window; risk_level }
    class Subscription { reference; commitment; amount_due; state; makers; deadline }
    class EligibilityDecision { rule_set; approved; results; inputs }
    class Reservation { amount; status }
    class ApprovalRequest { required_roles; status }
    class ApprovalDecision { role; decided_by; on_behalf_of }
    class SettlementInstruction { amount; confirmed_amount; status }
    class Journal { reference; purpose; content_hash }
    class JournalLine { account; side; amount }
    class Position { committed; called; funded; units }
    class Break { type; expected; actual; status }

    Investor "1" *-- "1..*" InvestorAccount
    InvestorAccount "1" <.. "0..*" Subscription
    Fund "1" <.. "0..*" Subscription
    Subscription "1" <.. "1..*" EligibilityDecision
    Subscription "1" <.. "0..1" Reservation
    Subscription "1" <.. "0..1" ApprovalRequest
    ApprovalRequest "1" *-- "0..*" ApprovalDecision
    Subscription "1" <.. "0..1" SettlementInstruction
    Subscription "1" <.. "0..*" Journal
    Journal "1" *-- "2..*" JournalLine
    InvestorAccount "1" <.. "0..*" Position
    Subscription "1" <.. "0..*" Break
```

Solid links stay inside one context and one database transaction. Dotted links cross contexts and are held as identifiers.

## Eligibility rules

The rules are plain functions with no database, clock or language model. Every decision stores the rule set version, each result with its explanation, and the inputs used.

| Rule | Checks | Demonstration limit |
|---|---|---|
| ELG-01 | Identity verified | Simulated check |
| ELG-02 | Account unrestricted | |
| ELG-03 | Accredited investor, not expired | |
| ELG-04 | Qualified purchaser, where the fund needs it | |
| ELG-05 | Subscription window open | |
| ELG-06 | Minimum investment | Set by fund |
| ELG-07 | Risk profile fits the fund | |
| ELG-08 | Share of assets in one fund | 25% |
| ELG-09 | Share of assets in alternatives | 50% |
| ELG-10 | Required documents on file | Accreditation letter, tax form, signed agreement |

These follow the shape of US private-fund rules. They are not legal advice.

## Approval tiers

| Amount | Who must approve |
|---|---|
| Under $250,000 | Operations manager |
| $250,000 and above | Operations manager and compliance officer |
| $1,000,000 and above | Both, and the finance controller |

Tables and columns are in the [database diagram](database-diagram.md).
