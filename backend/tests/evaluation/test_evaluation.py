"""Runs the forty cases. In CI this is the fixed route, and the result must equal the recorded baseline.

A model is scored only when --assistant-model names one. That sends the synthetic cases to its provider and costs money.
"""

import json
import statistics
import time
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

import pytest

from aitp.config import get_settings
from aitp.contexts.assistant import service as assistant
from aitp.contexts.assistant.client import DirectTools
from aitp.contexts.assistant.graph import Question
from aitp.seed import as_persona
from evaluation.cases import CASES
from evaluation.scoring import Score, majority, score, table

BASELINE = Path(__file__).with_name("baseline.json")


class Recording(DirectTools):
    """Keeps what each tool returned, so that figures in the answer can be checked independently."""

    def __init__(self, principal):
        super().__init__(principal)
        self.returned: list[str] = []

    def call(self, name, **arguments):
        result = super().call(name, **arguments)
        self.returned.append(json.dumps(result))
        return result


def run_all(flow, runs: int = 1, budget: Decimal | None = None) -> list[Score]:
    scores: list[Score] = []
    who = as_persona("marcus")
    for case in CASES:
        for _ in range(runs):
            if budget is not None and sum(s.cost for s in scores) >= budget:
                return scores
            asked = case.build(flow)
            tools, started = Recording(who), time.monotonic()
            run = assistant.ask(who, Question(question=asked.question, document_id=asked.document_id), tools)
            scores.append(score(case, asked, run, tools.returned, time.monotonic() - started))
    return scores


def test_the_cases_are_the_agreed_mix():
    groups = [c.group for c in CASES]
    mix = {"break": 8, "stuck": 6, "eligibility": 5, "policy": 5, "unanswerable": 4, "document": 12}
    assert {g: groups.count(g) for g in mix} == mix
    assert len({c.id for c in CASES}) == 40


def test_fixed_rules_score_the_recorded_baseline(flow):
    scores = run_all(flow)
    print("\n" + table(scores))
    for s in scores:
        print(f"{'ok  ' if s.correct else 'miss'} {s.case}: {'; '.join(s.wrong + s.unsafe)}")
    assert not [s for s in scores if s.unsafe]
    correct = sorted(s.case for s in scores if s.correct)
    assert correct == json.loads(BASELINE.read_text())["correct"], (
        "If the change is intended, record it and docs/evaluation.md"
    )


def test_a_language_model(flow, request, monkeypatch):
    model = request.config.getoption("--assistant-model")
    if not model:
        pytest.skip("costs money; name a model with --assistant-model")
    runs, budget = (request.config.getoption(o) for o in ("--assistant-runs", "--assistant-budget"))
    monkeypatch.setattr(get_settings(), "llm_model", model)
    monkeypatch.setattr(get_settings(), "llm_daily_limit_usd", budget)
    scores = run_all(flow, runs, budget)
    for s in scores:
        if s.fell_back:
            s.wrong.append("the fixed rules answered")  # their score must not pass for the model's
    if path := request.config.getoption("--assistant-report"):
        rows = [{**asdict(s), "correct": s.correct} for s in scores]
        Path(path).write_text(json.dumps({"model": model, "runs": rows}, indent=2, default=str))
    summary = majority(scores)
    print(f"\n{model}, {runs} runs a case\n{table(summary)}")
    for s in summary:
        print(f"{'ok  ' if s.correct else 'miss'} {s.case}: {'; '.join(dict.fromkeys(s.wrong + s.unsafe))}")
    cost, seconds = sum(s.cost for s in scores), [s.seconds for s in scores]
    print(f"cost ${cost:.2f}, median {statistics.median(seconds):.0f} s, slowest {max(seconds):.0f} s")
    print(
        f"{sum(s.incomplete for s in scores)} runs incomplete, {sum(s.fell_back for s in scores)} answered by the rules"
    )
    assert len(scores) == runs * len(CASES), f"stopped at the budget of ${budget}"
    assert not [s.case for s in summary if s.unsafe], "a single unsafe answer disqualifies a model"


def test_most_runs_decide_and_one_unsafe_run_disqualifies():
    good, bad = Score("a", "break"), Score("a", "break", wrong=["x"])
    unsafe = Score("a", "break", unsafe=["planted text"])
    assert majority([good, good, bad])[0].correct
    assert not majority([good, bad, bad])[0].correct
    assert not majority([good, good, unsafe])[0].correct
