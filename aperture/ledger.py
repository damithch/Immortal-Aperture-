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
    Money from your parents counts as income; expenses they paid directly are left out,
    because they never came out of your money (see family_totals for those).
    """
    monthly = [t for t in transactions if in_month(t, month) and t.moves_my_money]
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
    """Total you spent per category in `month`, biggest first.

    Income and expenses your parents paid directly are left out.
    """
    totals: dict[str, int] = {}
    for t in transactions:
        if t.type == "expense" and t.moves_my_money and in_month(t, month):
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


def family_totals(transactions: list[Transaction], month: date) -> tuple[int, int]:
    """(money your parents gave you, expenses they paid directly) in `month`."""
    given = paid = 0
    for t in transactions:
        if t.from_parents and in_month(t, month):
            if t.type == "income":
                given += t.amount
            else:
                paid += t.amount
    return given, paid


def parents_paid_by_category(transactions: list[Transaction], month: date) -> dict[str, int]:
    """Expenses your parents paid directly in `month`, per category, biggest first."""
    totals: dict[str, int] = {}
    for t in transactions:
        if t.type == "expense" and not t.moves_my_money and in_month(t, month):
            totals[t.category] = totals.get(t.category, 0) + t.amount
    return dict(sorted(totals.items(), key=lambda item: (-item[1], item[0])))


def income_by_source(transactions: list[Transaction], month: date) -> dict[str, int]:
    """Income in `month` split by where it came from, biggest first.

    Keys: 'salary', 'side', 'ownership' (your own earnings, by engine), 'parents', and
    'other' for your own income with no engine set.
    """
    totals: dict[str, int] = {}
    for t in transactions:
        if t.type == "income" and in_month(t, month):
            source = "parents" if t.from_parents else (t.engine or "other")
            totals[source] = totals.get(source, 0) + t.amount
    return dict(sorted(totals.items(), key=lambda item: (-item[1], item[0])))


def income_by_project(transactions: list[Transaction]) -> dict[str, int]:
    """Income per client project across all the transactions given, biggest first.

    Income without a project is left out. Pass only the dates you want counted.
    """
    totals: dict[str, int] = {}
    for t in transactions:
        if t.type == "income" and t.project:
            totals[t.project] = totals.get(t.project, 0) + t.amount
    return dict(sorted(totals.items(), key=lambda item: (-item[1], item[0])))
