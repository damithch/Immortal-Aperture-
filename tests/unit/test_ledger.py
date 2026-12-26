"""Unit tests for the monthly summary calculations (no database)."""

from datetime import date

import pytest

from aperture.ledger import category_totals, monthly_summary, previous_months
from aperture.models import Transaction

MONTH = date(2001, 5, 1)


def expense(day: date, amount: int, category: str = "food") -> Transaction:
    return Transaction(date=day, amount=amount, type="expense", category=category)


def income(day: date, amount: int, category: str = "pay") -> Transaction:
    return Transaction(date=day, amount=amount, type="income", category=category)


def test_monthly_summary_worked_example() -> None:
    transactions = [
        income(date(2001, 5, 1), 175_000),
        expense(date(2001, 5, 3), 100_000, "rent"),
        expense(date(2001, 5, 20), 15_000),
    ]

    summary = monthly_summary(transactions, MONTH)

    assert (summary.income, summary.expenses, summary.savings) == (175_000, 115_000, 60_000)
    assert summary.savings_rate == pytest.approx(0.343, abs=0.001)


def test_no_income_gives_a_zero_rate_not_an_error() -> None:
    summary = monthly_summary([expense(date(2001, 5, 3), 2_000)], MONTH)

    assert summary.savings == -2_000
    assert summary.savings_rate == 0.0


def test_empty_month() -> None:
    summary = monthly_summary([], MONTH)

    assert (summary.income, summary.expenses, summary.savings, summary.savings_rate) == (
        0,
        0,
        0,
        0.0,
    )


def test_other_months_are_left_out() -> None:
    transactions = [
        income(date(2001, 4, 30), 9_999),
        income(date(2001, 5, 31), 1_000),
        expense(date(2001, 6, 1), 9_999),
        expense(date(2000, 5, 15), 9_999),
    ]

    summary = monthly_summary(transactions, date(2001, 5, 17))

    assert summary.month == MONTH
    assert (summary.income, summary.expenses) == (1_000, 0)


def test_spending_more_than_income_gives_a_negative_rate() -> None:
    summary = monthly_summary([income(MONTH, 1_000), expense(MONTH, 1_500)], MONTH)

    assert summary.savings == -500
    assert summary.savings_rate == pytest.approx(-0.5)


def test_category_totals_adds_expenses_per_category_biggest_first() -> None:
    transactions = [
        expense(date(2001, 5, 2), 300, "food"),
        expense(date(2001, 5, 9), 700, "transport"),
        expense(date(2001, 5, 30), 500, "food"),
        income(date(2001, 5, 1), 50_000),
        expense(date(2001, 6, 1), 9_999, "food"),
    ]

    assert category_totals(transactions, MONTH) == {"food": 800, "transport": 700}
    assert list(category_totals(transactions, MONTH)) == ["food", "transport"]


def test_category_totals_empty_month() -> None:
    assert category_totals([], MONTH) == {}


def test_previous_months_crosses_the_year() -> None:
    assert previous_months(date(2001, 2, 14), 3) == [
        date(2000, 11, 1),
        date(2000, 12, 1),
        date(2001, 1, 1),
    ]
