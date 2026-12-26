"""Monthly summary calculations. Pure functions: no database, just values in and answers out."""

from datetime import date

from aperture.models import MonthlySummary, Transaction


def first_of_month(day: date) -> date:
    """Return the first day of the month that `day` is in."""
    return day.replace(day=1)


def in_month(transaction: Transaction, month: date) -> bool:
    """True if the transaction falls in the same year and month as `month`."""
    return (transaction.date.year, transaction.date.month) == (month.year, month.month)


def monthly_summary(transactions: list[Transaction], month: date) -> MonthlySummary:
    """income, expenses, savings = income - expenses, savings_rate = savings / income.

    Only transactions in `month` count (any day of the month can be passed in).
    savings_rate is 0.0 when there was no income, so nothing divides by zero.
    """
    monthly = [t for t in transactions if in_month(t, month)]
    income = sum(t.amount for t in monthly if t.type == "income")
    expenses = sum(t.amount for t in monthly if t.type == "expense")
    savings = income - expenses
    savings_rate = savings / income if income > 0 else 0.0
    return MonthlySummary(
        month=first_of_month(month),
        income=income,
        expenses=expenses,
        savings=savings,
        savings_rate=savings_rate,
    )


def category_totals(transactions: list[Transaction], month: date) -> dict[str, int]:
    """Total spent per category in `month`, biggest first. Income is left out."""
    totals: dict[str, int] = {}
    for t in transactions:
        if t.type == "expense" and in_month(t, month):
            totals[t.category] = totals.get(t.category, 0) + t.amount
    return dict(sorted(totals.items(), key=lambda item: (-item[1], item[0])))


def previous_months(today: date, count: int) -> list[date]:
    """First days of the `count` full months before the month `today` is in, oldest first."""
    months = []
    year, month = today.year, today.month
    for _ in range(count):
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
        months.append(date(year, month, 1))
    return months[::-1]
