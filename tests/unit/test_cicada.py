"""Unit tests for the what-if scenarios (no database)."""

from datetime import date

import pytest

from aperture.cicada import (
    baseline_from_history,
    compare_scenarios,
    first_month_at_target,
    monthly_saving,
    run_scenario,
    validate_overrides,
)
from aperture.models import ScenarioInput, Transaction
from aperture.wisdom import project_balance

BASELINE = ScenarioInput(
    start=100_000,
    monthly_income=175_000,
    category_expenses={"rent": 75_000, "food": 40_000},
)


def test_empty_overrides_match_the_baseline_projection() -> None:
    assert run_scenario(BASELINE, {}, 24) == project_balance(100_000, 60_000, 24)


def test_empty_overrides_match_the_baseline_projection_with_growth() -> None:
    grown = ScenarioInput(100_000, 175_000, {"rent": 75_000, "food": 40_000}, annual_return=0.1)

    assert run_scenario(grown, {}, 24) == project_balance(100_000, 60_000, 24, 0.1)


def test_a_raise_reaches_the_target_no_later() -> None:
    rows = compare_scenarios(BASELINE, {"raise": {"income_change": 50_000}}, 1_000_000, 36)

    assert [row["name"] for row in rows] == ["baseline", "raise"]
    assert rows[0]["months_to_target"] == 15
    assert rows[1]["months_to_target"] == 9
    assert rows[1]["final_balance"] > rows[0]["final_balance"]


def test_income_change_starts_in_from_month() -> None:
    balances = run_scenario(BASELINE, {"income_change": 50_000, "from_month": 3}, 3)

    assert balances == [160_000, 220_000, 330_000]


def test_cut_one_category() -> None:
    overrides = validate_overrides({"expense_cut_pct": 0.25, "category": " Food "})

    assert monthly_saving(BASELINE, overrides, 1) == 70_000  # food 40,000 -> 30,000


def test_cut_all_spending() -> None:
    assert monthly_saving(BASELINE, {"expense_cut_pct": 0.2}, 1) == 83_000


def test_cutting_a_category_you_never_spend_on_changes_nothing() -> None:
    overrides = {"expense_cut_pct": 0.5, "category": "travel"}

    assert run_scenario(BASELINE, overrides, 6) == run_scenario(BASELINE, {}, 6)


@pytest.mark.parametrize(
    "bad",
    [
        {"salary": 5},
        {"income_change": 10.5},
        {"income_change": True},
        {"from_month": 0},
        {"expense_cut_pct": -0.1},
        {"expense_cut_pct": 1.5},
        {"category": "food"},
        {"expense_cut_pct": 0.1, "category": "  "},
    ],
)
def test_bad_overrides_are_refused(bad: dict) -> None:
    with pytest.raises(ValueError):
        run_scenario(BASELINE, bad, 12)


def test_baseline_is_a_reserved_name() -> None:
    with pytest.raises(ValueError, match="baseline"):
        compare_scenarios(BASELINE, {"baseline": {}}, 1_000_000, 12)


def test_target_not_reached_within_the_forecast() -> None:
    rows = compare_scenarios(BASELINE, {}, 10_000_000, 12)

    assert rows == [{"name": "baseline", "final_balance": 820_000, "months_to_target": None}]


def test_first_month_at_target() -> None:
    assert first_month_at_target(500, [600, 700], 400) == 0
    assert first_month_at_target(500, [600, 700], 700) == 2
    assert first_month_at_target(500, [600, 700], 800) is None


def test_baseline_from_history_averages_active_months() -> None:
    months = [date(2001, 3, 1), date(2001, 4, 1), date(2001, 5, 1)]
    transactions = [  # March has nothing, so only April and May count
        Transaction(date(2001, 4, 1), 100_000, "income", "pay"),
        Transaction(date(2001, 4, 2), 30_000, "expense", "food"),
        Transaction(date(2001, 5, 1), 120_000, "income", "pay"),
        Transaction(date(2001, 5, 2), 50_000, "expense", "food"),
        Transaction(date(2001, 5, 3), 9_001, "expense", "rent"),
    ]

    baseline = baseline_from_history(250_000, transactions, months, 0.05)

    assert baseline == ScenarioInput(250_000, 110_000, {"food": 40_000, "rent": 4_500}, 0.05)


def test_baseline_from_history_without_transactions() -> None:
    assert baseline_from_history(0, [], [date(2001, 5, 1)]) is None
