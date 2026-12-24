from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from aitp.contexts.eligibility.rules import RULES, Facts, evaluate

GOOD = Facts(
    as_of=date(2026, 6, 1),
    commitment=D(100000),
    kyc_status="VERIFIED",
    accredited=True,
    accreditation_expires=date(2027, 1, 1),
    qualified_purchaser=True,
    risk_class="AGGRESSIVE",
    investable_assets=D(1000000),
    documents=("ACCREDITATION_LETTER", "TAX_FORM"),
    account_status="ACTIVE",
    agreement_signed=True,
    fund_status="OPEN",
    window_opens=date(2026, 1, 1),
    window_closes=date(2026, 12, 31),
    minimum=D(100000),
    needs_qualified_purchaser=True,
    fund_risk="AGGRESSIVE",
    committed_to_fund=D(0),
    committed_to_alternatives=D(0),
)


def failed(**changes):
    return [r.rule for r in evaluate(replace(GOOD, **changes)) if not r.passed]


def test_good_case_passes_and_explains_every_rule():
    results = evaluate(GOOD)
    assert len(results) == len(RULES) == 10
    assert all(r.passed and r.explanation for r in results)


@pytest.mark.parametrize(
    ("changes", "rule"),
    [
        ({"kyc_status": "REVIEW"}, "ELG-01"),
        ({"account_status": "RESTRICTED"}, "ELG-02"),
        ({"accredited": False}, "ELG-03"),
        ({"accreditation_expires": date(2026, 5, 31)}, "ELG-03"),
        ({"qualified_purchaser": False}, "ELG-04"),
        ({"window_closes": date(2026, 5, 31)}, "ELG-05"),
        ({"fund_status": "CLOSED"}, "ELG-05"),
        ({"commitment": D("99999.99")}, "ELG-06"),
        ({"risk_class": "MODERATE"}, "ELG-07"),
        ({"committed_to_fund": D("150000.01")}, "ELG-08"),
        ({"committed_to_alternatives": D("400000.01")}, "ELG-09"),
        ({"documents": ("TAX_FORM",)}, "ELG-10"),
        ({"agreement_signed": False}, "ELG-10"),
    ],
)
def test_each_rule_fails_alone(changes, rule):
    assert failed(**changes) == [rule]


def test_limits_are_inclusive():
    assert failed(committed_to_fund=D(150000), committed_to_alternatives=D(400000)) == []


def test_zero_assets_does_not_divide_by_zero():
    assert failed(investable_assets=D(0)) == ["ELG-08", "ELG-09"]
