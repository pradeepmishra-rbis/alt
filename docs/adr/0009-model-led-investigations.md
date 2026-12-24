# ADR 9: A model may lead an investigation, and code limits it

**Status:** accepted. Replaces the second and third points of [ADR 6](0006-ai-boundaries.md).

## Context

The fixed rules choose specialists by keywords and read only labelled forms. They get 18 of the 40 [test cases](../evaluation.md) right. They never open a sponsor's letter, so they cannot say why a sponsor's figure differs.

## Decision

- With a model configured, the model chooses the checks, reads documents and writes the report.
- Plain code decides which records belong to the case, how much may be spent, whether a claim is supported by its source, and whether a cause is proven.
- The model that reads a document has no tools. The model that has tools never sees a document's text.
- Recommendations come from the deterministic specialists.
- Tools stay read-only, and each recommendation still waits for a person.
- Without a model, or when it fails, the fixed route answers.

## Consequences

- Unusual questions and free text can be handled, at a cost for each question.
- Answers can differ between runs. The evaluation runs each case several times for this reason.
- Hidden text in a document gains a narrow path: a quote that passes the check reaches the lead and could influence which record *of the same case* it checks next. Before, document text had no influence at all.
- The design is meant for any provider that supports tools and structured output. Only the form of the requests to Claude is tested so far.

## Alternatives

**Rules only.** Safe and free, but new wording needs new code.

**One model with every tool and the documents.** Simpler, but an instruction hidden in a document would then sit next to the tools.

**A second model as judge.** It could catch poor reasoning. It adds cost, can be fooled by the same text, and cannot replace a check in code. It may be worth measuring later.
