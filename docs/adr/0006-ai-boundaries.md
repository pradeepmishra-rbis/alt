# ADR 6: The assistant reads and people act

**Status:** accepted. [ADR 9](0009-model-led-investigations.md) lets a model plan and read when one is configured. The other points stand.

## Decision

- All tools are read-only and run with the token of the person asking.
- Planning and specialist work are deterministic code in LangGraph. A model, if configured, only writes the final wording.
- Plain code checks the amounts, dates and references in the answer against the evidence.
- Every recommendation waits for a person, and accepting it changes nothing in the core.
- Agents call one gateway interface. No vendor library appears outside it.

## Consequences

- The whole assistant runs and is tested with no provider, and answers are repeatable.
- It understands unusual questions less well than a model-led planner. The graph allows the supervisor to become model-led later, behind the same tools and checks.

## Alternatives

A model that plans and calls tools by itself is more flexible, but harder to test and to defend in a regulated process. Letting it write, even with confirmation, was left for later. See the note on proposals in [AI architecture](../ai-architecture.md#mcp).
