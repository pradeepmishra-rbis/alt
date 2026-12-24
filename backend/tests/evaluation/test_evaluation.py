"""Runs the forty cases. In CI this is today's fixed route, and the result must equal the recorded baseline."""

import json
import time
from pathlib import Path

from aitp.contexts.assistant import service as assistant
from aitp.contexts.assistant.client import DirectTools
from aitp.contexts.assistant.graph import Question
from aitp.seed import as_persona
from evaluation.cases import CASES
from evaluation.scoring import Score, score, table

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


def run_all(flow) -> list[Score]:
    scores = []
    who = as_persona("marcus")
    for case in CASES:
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
