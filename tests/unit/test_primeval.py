"""Unit tests for the daily budget calculations (no database)."""

from datetime import date, timedelta

import pytest

from aperture.models import Bill, Transaction
from aperture.primeval import (
    average_daily_spend,
    balance_at_start_of,
    bills_due_between,
    runway_days,
    safe_to_spend_today,
    spent_today,
)

TODAY = date(2001, 5, 10)
YESTERDAY = TODAY - timedelta(days=1)


def expense(day: date, amount: int, kind: str | None = None) -> Transaction:
    return Transaction(date=day, amount=amount, type="expense", category="food", kind=kind)


def income(day: date, amount: int) -> Transaction:
    return Transaction(date=day, amount=amount, type="income", category="pay")


def test_safe_to_spend_today() -> None:
    assert safe_to_spend_today(30_000, 15_000, 5_000, 10) == 1_000


def test_safe_to_spend_is_never_below_zero() -> None:
    assert safe_to_spend_today(10_000, 15_000, 0, 5) == 0


@pytest.mark.parametrize("days", [0, -1])
def test_safe_to_spend_needs_a_future_income_date(days: int) -> None:
    with pytest.raises(ValueError):
        safe_to_spend_today(30_000, 0, 0, days)


def test_spent_today_counts_only_todays_expenses() -> None:
    transactions = [
        expense(TODAY, 300),
        expense(TODAY, 100),
        expense(YESTERDAY, 999),
        income(TODAY, 5_000),
    ]

    assert spent_today(transactions, TODAY) == 400
    assert spent_today([], TODAY) == 0


def test_runway_days() -> None:
    assert runway_days(30_000, 1_500) == 20
    assert runway_days(-500, 1_500) == 0


def test_runway_without_spending_is_none() -> None:
    assert runway_days(30_000, 0) is None


def test_average_uses_days_since_tracking_started() -> None:
    transactions = [expense(YESTERDAY, 1_000), expense(TODAY, 500)]

    assert average_daily_spend(transactions, YESTERDAY, TODAY) == 750


def test_average_uses_at_most_30_days() -> None:
    inside, outside = TODAY - timedelta(days=29), TODAY - timedelta(days=30)
    transactions = [expense(outside, 90_000), expense(inside, 3_000)]

    assert average_daily_spend(transactions, date(2001, 1, 1), TODAY) == 100


def test_average_ignores_fixed_expenses_and_income() -> None:
    transactions = [expense(TODAY, 40_000, "fixed"), expense(TODAY, 600), income(TODAY, 9_000)]

    assert average_daily_spend(transactions, TODAY, TODAY) == 600


def test_average_without_spending_is_zero() -> None:
    assert average_daily_spend([], None, TODAY) == 0
    assert average_daily_spend([], YESTERDAY, TODAY) == 0


def test_balance_applies_transactions_from_snapshot_date_to_yesterday() -> None:
    transactions = [
        expense(YESTERDAY - timedelta(days=1), 7_000),
        expense(YESTERDAY, 1_000),
        income(YESTERDAY, 300),
        expense(TODAY, 400),
    ]

    assert balance_at_start_of(TODAY, 10_000, YESTERDAY, transactions) == 9_300
    assert balance_at_start_of(TODAY, 10_000, TODAY, transactions) == 10_000


def test_bills_include_start_but_not_end() -> None:
    bills = [
        Bill("early", 1, 9),
        Bill("start", 10, 10),
        Bill("last", 100, 24),
        Bill("end", 1000, 25),
    ]

    assert bills_due_between(bills, date(2001, 5, 10), date(2001, 5, 25)) == 110


def test_bills_cross_into_the_next_year() -> None:
    bills = [Bill("rent", 500, 5)]

    assert bills_due_between(bills, date(2001, 12, 20), date(2002, 1, 10)) == 500


def test_bill_on_the_31st_falls_on_the_last_day_of_short_months() -> None:
    bills = [Bill("rent", 500, 31)]

    assert bills_due_between(bills, date(2001, 2, 20), date(2001, 3, 1)) == 500
    assert bills_due_between(bills, date(2001, 2, 20), date(2001, 2, 28)) == 0
