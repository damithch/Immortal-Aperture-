"""Forecasts and rank progress. Pure functions: no database, just values in and answers out."""

import math
from collections.abc import Iterator
from datetime import date, timedelta

from aperture.models import ForecastEntry, Rank, Transaction

MAX_MONTHS = 1200  # 100 years: past this, a target counts as unreachable
DAYS_PER_MONTH = 365.25 / 12
REVENUE_WINDOW_DAYS = 30

BALANCE_KINDS = {"net_worth", "fund"}  # ranks measured by your balance
INCOME_KINDS = {"salary": "salary", "recurring_revenue": "side"}  # rank kind -> income engine


def _balances(start: int, monthly_saving: int, annual_return: float) -> Iterator[int]:
    """Yield the balance after each month, rounded to whole rupees, forever."""
    rate = annual_return / 12
    balance = start
    while True:
        balance = round(balance * (1 + rate) + monthly_saving)
        yield balance


def project_balance(
    start: int, monthly_saving: int, months: int, annual_return: float = 0.0
) -> list[int]:
    """Each month: balance = balance * (1 + r/12) + monthly_saving. Round to whole rupees."""
    balances = _balances(start, monthly_saving, annual_return)
    return [next(balances) for _ in range(months)]


def exact_months_to_target(
    start: int, monthly_saving: int, target: int, annual_return: float = 0.0
) -> float | None:
    """Months until the balance reaches `target`, with a fraction for the last month.

    None if the target is unreachable (the balance stops growing before it gets there).
    """
    if start >= target:
        return 0.0
    previous = start
    for month, balance in enumerate(_balances(start, monthly_saving, annual_return), 1):
        if balance >= target:
            return month - 1 + (target - previous) / (balance - previous)
        if balance <= previous or month >= MAX_MONTHS:
            return None
        previous = balance
    return None  # never reached: the loop above always returns


def months_to_target(
    start: int, monthly_saving: int, target: int, annual_return: float = 0.0
) -> int | None:
    """Whole months until the balance reaches `target`.

    None if the target is unreachable (saving <= 0 and no growth).
    """
    exact = exact_months_to_target(start, monthly_saving, target, annual_return)
    if exact is None:
        return None
    whole = int(exact)
    return whole if exact == whole else whole + 1


def purchase_delay_days(
    start: int, monthly_saving: int, target: int, purchase: int, annual_return: float = 0.0
) -> int | None:
    """How many days spending `purchase` today pushes back reaching `target`.

    None if the target is unreachable with or without the purchase.
    """
    before = exact_months_to_target(start, monthly_saving, target, annual_return)
    after = exact_months_to_target(start - purchase, monthly_saving, target, annual_return)
    if before is None or after is None:
        return None
    days = (after - before) * DAYS_PER_MONTH
    return max(0, round(days))


def required_monthly_saving(start: int, target: int, months: int, annual_return: float) -> int:
    """PMT = (T - B(1+i)^n) * i / ((1+i)^n - 1), i = annual_return / 12; if i == 0: (T - B) / n.

    Rounded up to whole rupees, and never below 0 (0 means growth alone gets you there).
    """
    if months <= 0:
        raise ValueError("Months must be at least 1.")
    rate = annual_return / 12
    if rate == 0:
        needed = -((start - target) // months)  # (T - B) / n, rounded up
    else:
        growth = (1 + rate) ** months
        needed = math.ceil((target - start * growth) * rate / (growth - 1))
    return max(0, needed)


def required_growth_rate(current: int, target: int, months: int) -> float:
    """(target / current) ** (1 / months) - 1"""
    if current <= 0:
        raise ValueError("Current value must be greater than zero.")
    if months <= 0:
        raise ValueError("Months must be at least 1.")
    return (target / current) ** (1 / months) - 1


def rank_status(
    rank: Rank, current_value: int, start_value: int, start_date: date, today: date
) -> str:
    """Compare actual progress with linear expected progress: 'ahead' (>110%), 'on_track'
    (90–110%), 'behind'.

    Expected progress grows in a straight line from `start_value` on `start_date` to the
    target on the deadline. A reached target is 'ahead'; a missed deadline is 'behind'.
    """
    if current_value >= rank.target:
        return "ahead"
    total_days = (rank.deadline - start_date).days
    needed = rank.target - start_value
    if today >= rank.deadline or total_days <= 0 or needed <= 0:
        return "behind"

    elapsed = min(max((today - start_date).days, 0), total_days)
    expected = needed * elapsed / total_days
    actual = current_value - start_value
    if expected <= 0:
        return "ahead" if actual > 0 else "on_track"
    ratio = actual / expected
    if ratio > 1.10:
        return "ahead"
    if ratio >= 0.90:
        return "on_track"
    return "behind"


def months_between(start: date, end: date) -> int:
    """Whole calendar months from `start` to `end`, never below 0."""
    return max(0, (end.year - start.year) * 12 + end.month - start.month)


def income_last_30_days(transactions: list[Transaction], engine: str, today: date) -> int:
    """Income from one engine ('salary' or 'side') over the 30 days ending `today`."""
    start = today - timedelta(days=REVENUE_WINDOW_DAYS - 1)
    return sum(
        t.amount
        for t in transactions
        if t.type == "income" and t.engine == engine and start <= t.date <= today
    )


def average_saving(savings: list[int]) -> int:
    """Average of monthly savings, rounded down; 0 when there are none."""
    return sum(savings) // len(savings) if savings else 0


def predict_saving(past_savings: list[int]) -> int:
    """Predict next month's saving: the average of the past months given (0 if none)."""
    return average_saving(past_savings)


def months_needing_actuals(entries: list[ForecastEntry], today: date) -> list[date]:
    """Months that are over but whose actual saving isn't filled in yet, oldest first."""
    this_month = today.replace(day=1)
    months = {e.for_month for e in entries if e.actual_saving is None and e.for_month < this_month}
    return sorted(months)


def average_miss(entries: list[ForecastEntry]) -> int | None:
    """Average gap between predicted and actual saving, ignoring direction.

    Only months with an actual count. None if there are none yet.
    """
    gaps = [
        abs(e.actual_saving - e.predicted_saving) for e in entries if e.actual_saving is not None
    ]
    return sum(gaps) // len(gaps) if gaps else None
