"""Daily budget calculations. Pure functions: no database, just values in and answers out."""

from calendar import monthrange
from datetime import date, timedelta

from aperture.models import Bill, Transaction

SPEND_WINDOW_DAYS = 30


def safe_to_spend_today(
    balance: int, bills_due: int, savings_target: int, days_until_income: int
) -> int:
    """(balance - bills_due - savings_target) // days_until_income, never below 0."""
    if days_until_income <= 0:
        raise ValueError("Days until the next income must be at least 1.")
    return max(0, (balance - bills_due - savings_target) // days_until_income)


def spent_today(transactions: list[Transaction], day: date) -> int:
    """Add up what you spent on `day`. Expenses your parents paid directly don't count."""
    return sum(
        t.amount for t in transactions if t.type == "expense" and t.moves_my_money and t.date == day
    )


def runway_days(balance: int, avg_daily_spend: int) -> int | None:
    """Whole days the balance lasts at this spending, or None if there's no spending yet."""
    if avg_daily_spend <= 0:
        return None
    return max(0, balance // avg_daily_spend)


def average_daily_spend(
    transactions: list[Transaction], tracking_since: date | None, today: date
) -> int:
    """Average non-fixed spending per day over the last 30 days, rounded up.

    Uses fewer days if tracking started less than 30 days ago. Expenses your parents paid
    directly don't count, because they don't use up your balance.
    """
    if tracking_since is None or tracking_since > today:
        return 0
    start = max(tracking_since, today - timedelta(days=SPEND_WINDOW_DAYS - 1))
    total = sum(
        t.amount
        for t in transactions
        if t.type == "expense"
        and t.moves_my_money
        and t.kind != "fixed"
        and start <= t.date <= today
    )
    days = (today - start).days + 1
    return (total + days - 1) // days


def balance_at_start_of(
    day: date, snapshot_amount: int, snapshot_date: date, transactions: list[Transaction]
) -> int:
    """Balance before any of `day`'s transactions.

    The snapshot is the balance before spending on its own date, so everything logged
    from that date up to the day before `day` is applied to it. Expenses your parents paid
    directly are skipped: that money never left your hands.
    """
    balance = snapshot_amount
    for t in transactions:
        if t.moves_my_money and snapshot_date <= t.date < day:
            balance += t.amount if t.type == "income" else -t.amount
    return balance


def bills_due_between(bills: list[Bill], start: date, end: date) -> int:
    """Total of bills due from `start` up to the day before `end`.

    A due day that a month doesn't have (like the 31st) means that month's last day.
    """
    total = 0
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        last_day = monthrange(year, month)[1]
        for bill in bills:
            if start <= date(year, month, min(bill.due_day, last_day)) < end:
                total += bill.amount
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return total
