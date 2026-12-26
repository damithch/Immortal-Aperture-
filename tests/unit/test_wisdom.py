"""Unit tests for the forecast and rank calculations (no database)."""

from datetime import date

import pytest

from aperture.models import ForecastEntry, Rank, Transaction
from aperture.wisdom import (
    average_miss,
    average_saving,
    exact_months_to_target,
    income_last_30_days,
    months_between,
    months_needing_actuals,
    months_to_target,
    predict_saving,
    project_balance,
    purchase_delay_days,
    rank_status,
    required_growth_rate,
    required_monthly_saving,
)

START = date(2001, 1, 1)
RANK = Rank(rank=1, name="Foundation", target=1_000_000, deadline=date(2001, 11, 28), kind="fund")


def test_project_balance_without_growth() -> None:
    assert project_balance(0, 60_000, 12)[-1] == 720_000
    assert project_balance(100, 10, 3) == [110, 120, 130]


def test_project_balance_with_growth_rounds_each_month() -> None:
    assert project_balance(1_000_000, 0, 2, 0.12) == [1_010_000, 1_020_100]


def test_months_to_target_worked_examples() -> None:
    assert months_to_target(0, 60_000, 1_000_000) == 17
    assert months_to_target(0, 0, 1_000_000) is None


def test_months_to_target_exact_month_and_already_reached() -> None:
    assert months_to_target(0, 100_000, 1_200_000) == 12
    assert months_to_target(2_000_000, 0, 1_000_000) == 0


def test_months_to_target_growth_alone_gets_there() -> None:
    assert months_to_target(1_000_000, 0, 1_010_000, 0.12) == 1


def test_months_to_target_unreachable_when_the_balance_shrinks() -> None:
    assert months_to_target(100_000, -1_000, 1_000_000, 0.0) is None
    assert months_to_target(100_000, -2_000, 1_000_000, 0.12) is None


def test_exact_months_has_a_fraction_for_the_last_month() -> None:
    assert exact_months_to_target(0, 60_000, 1_000_000) == pytest.approx(16.667, abs=0.001)


def test_purchase_delay_days() -> None:
    # Rs 30,000 is half a month of saving at Rs 60,000 a month: about 15 days.
    assert purchase_delay_days(0, 60_000, 1_000_000, 30_000) == 15
    assert purchase_delay_days(0, 0, 1_000_000, 30_000) is None


def test_purchase_delay_when_the_target_is_already_reached() -> None:
    assert purchase_delay_days(2_000_000, 60_000, 1_000_000, 30_000) == 0


def test_required_monthly_saving_without_growth() -> None:
    assert required_monthly_saving(0, 1_200_000, 12, 0.0) == 100_000
    assert required_monthly_saving(0, 100, 3, 0.0) == 34  # rounded up, never short


def test_required_monthly_saving_with_growth_reaches_the_target() -> None:
    needed = required_monthly_saving(0, 1_200_000, 12, 0.12)

    assert needed < 100_000
    assert project_balance(0, needed, 12, 0.12)[-1] >= 1_200_000
    assert project_balance(0, needed - 1, 12, 0.12)[-1] < 1_200_000


def test_required_monthly_saving_is_never_negative() -> None:
    assert required_monthly_saving(2_000_000, 1_000_000, 12, 0.0) == 0


def test_required_monthly_saving_needs_a_month() -> None:
    with pytest.raises(ValueError):
        required_monthly_saving(0, 1_000, 0, 0.0)


def test_required_growth_rate() -> None:
    assert required_growth_rate(1_000, 2_000, 1) == 1.0
    assert required_growth_rate(1_000, 4_000, 2) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        required_growth_rate(0, 2_000, 1)


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        (500_000, "on_track"),  # exactly halfway at the halfway date
        (460_000, "on_track"),  # 92% of the expected progress
        (560_000, "ahead"),  # 112%
        (440_000, "behind"),  # 88%
    ],
)
def test_rank_status_compares_with_a_straight_line(current: int, expected: str) -> None:
    halfway = date(2001, 6, 15)  # 165 of 331 days, close enough to half

    assert rank_status(RANK, current, 0, START, halfway) == expected


def test_rank_status_edges() -> None:
    assert rank_status(RANK, 1_000_000, 0, START, START) == "ahead"  # target reached
    assert rank_status(RANK, 999_999, 0, START, RANK.deadline) == "behind"  # deadline passed
    assert rank_status(RANK, 0, 0, START, START) == "on_track"  # nothing expected yet
    assert rank_status(RANK, 10, 0, START, START) == "ahead"


def test_rank_status_counts_from_the_start_value() -> None:
    halfway = date(2001, 6, 15)

    assert rank_status(RANK, 700_000, 400_000, START, halfway) == "on_track"
    assert rank_status(RANK, 500_000, 400_000, START, halfway) == "behind"


def test_months_between() -> None:
    assert months_between(date(2001, 1, 31), date(2001, 3, 1)) == 2
    assert months_between(date(2001, 3, 1), date(2001, 1, 1)) == 0


def test_income_last_30_days_counts_one_engine() -> None:
    today = date(2001, 5, 30)
    transactions = [
        Transaction(date(2001, 5, 1), 1_000, "income", "client", engine="side"),
        Transaction(date(2001, 4, 30), 9_999, "income", "client", engine="side"),  # too old
        Transaction(date(2001, 5, 10), 9_999, "income", "pay", engine="salary"),
        Transaction(date(2001, 5, 30), 500, "income", "client", engine="side"),
    ]

    assert income_last_30_days(transactions, "side", today) == 1_500


def test_average_saving() -> None:
    assert average_saving([60_000, 30_000, 0]) == 30_000
    assert average_saving([]) == 0


def entry(month: int, predicted: int, actual: int | None = None) -> ForecastEntry:
    return ForecastEntry(date(2001, month, 1), date(2001, month, 1), predicted, actual)


def test_predict_saving_is_the_recent_average() -> None:
    assert predict_saving([60_000, 50_000, 40_000]) == 50_000
    assert predict_saving([]) == 0


def test_months_needing_actuals_skips_this_month_and_filled_ones() -> None:
    entries = [entry(5, 100), entry(3, 100, actual=90), entry(4, 100), entry(6, 100)]

    assert months_needing_actuals(entries, date(2001, 6, 15)) == [
        date(2001, 4, 1),
        date(2001, 5, 1),
    ]


def test_average_miss_ignores_direction_and_pending_months() -> None:
    entries = [entry(3, 60_000, 55_000), entry(4, 60_000, 70_000), entry(5, 60_000)]

    assert average_miss(entries) == 7_500
    assert average_miss([entry(5, 60_000)]) is None
