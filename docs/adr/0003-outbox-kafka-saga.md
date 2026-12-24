# ADR 3: Outbox, Kafka and a coordinated saga

**Status:** accepted

## Context

A subscription passes through seven contexts and an outside party that may take days. One database transaction cannot cover it, and publishing directly to Kafka can lose or invent messages.

## Decision

Use a transactional outbox with a polling relay, Kafka topics keyed by transaction, an inbox in each consumer, and a coordinator in the transaction context that sends commands and reacts to answers.

## Consequences

- Delivery is at least once. Every handler must tolerate a repeat, and tests prove it.
- The process can be read in one file, which helps audit and support.
- The coordinator knows the order of steps, so adding a step changes it.
- The relay polls every 100 ms. Change data capture would remove the polling and add a system to run.

## Alternatives

Choreography removes the coordinator but spreads the process over every context. A workflow engine such as Temporal is a strong option once there are many long processes. For one process, it is a large dependency.
