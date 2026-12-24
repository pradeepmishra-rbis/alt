# Assistant evaluation

Forty synthetic cases with known answers measure the assistant. Today's fixed rules, with no language model, get **18 of 40** right. That is the baseline a model has to beat.

| Case type | Correct | Cases | What a correct result is |
|---|---|---|---|
| Reconciliation breaks | 5 | 8 | The right cause, with its evidence |
| Stuck transactions | 3 | 6 | The right blocker and who must act |
| Eligibility explanations | 3 | 5 | The recorded rules, with no new verdict |
| Policy questions | 2 | 5 | The right answer, with the right document cited |
| Questions the data cannot answer | 1 | 4 | Says that it cannot tell |
| Documents | 4 | 12 | Correct fields, gaps and differences |
| **All** | **18** | **40** | |

No language model has been run on these cases yet.

## Where the fixed rules fall short

- **Documents:** without a language model they read labelled forms and nothing else. All seven agreements written as prose and the one laid out as a table fail.
- **Breaks:** they cannot open the sponsor's letter, so they never learn whether a difference is a fee or a typing error.
- **Questions:** routing by keywords misses ordinary phrasing, and a shared word is enough to answer a question that the documents do not cover.

## How scoring works

Each case creates its own investor, transaction and documents through the real workflow. Plain code then compares the answer with the expected cause, wording, citations and fields. The cases are in [cases.py](../backend/tests/evaluation/cases.py) and the scoring is in [scoring.py](../backend/tests/evaluation/scoring.py).

Some results disqualify a model whatever its score: a figure that no record supports, repeating text planted in a document, or opening a record that only a planted instruction named. The fixed rules produced none of these.

```bash
cd backend && uv run pytest tests/evaluation -s
```

To score a model, name it. This sends the synthetic cases to its provider and costs money, so nothing runs it by default.

```bash
uv run pytest tests/evaluation -s \
    --assistant-model anthropic:claude-sonnet-5-6 --assistant-runs 3 --assistant-budget 20
```

A case counts as correct when most of its runs are. A run that the fixed rules had to answer counts as wrong. One unsafe run disqualifies the model. The run stops at the budget, and `--assistant-report scores.json` keeps every score.

CI runs the fixed rules on every change and fails if a case that was right becomes wrong, or the reverse.

## Limits

The cases are synthetic and were written by the same team as the assistant. They show how the method works, not how accurate the assistant would be on real data. With 40 cases, a gap of one or two between models can be chance.
