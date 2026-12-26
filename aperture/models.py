"""Plain data objects passed between the database and the rest of the app."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Transaction:
    """One income or expense. `amount` is whole rupees and always positive."""

    date: date
    amount: int
    type: str  # 'income' or 'expense'
    category: str
    kind: str | None = None  # 'fixed' or 'variable'
    engine: str | None = None  # 'salary', 'side' or 'ownership' (income only)
    note: str | None = None
    id: int | None = None  # set by the database when saved


@dataclass(frozen=True)
class BudgetSettings:
    """The numbers the daily budget is based on."""

    monthly_income: int
    savings_target: int
    next_income_date: date


@dataclass(frozen=True)
class Bill:
    """A bill due on the same day every month."""

    name: str
    amount: int
    due_day: int


@dataclass(frozen=True)
class BalanceSnapshot:
    """Your balance on `date`, before that day's spending."""

    date: date
    amount: int


@dataclass(frozen=True)
class MonthlySummary:
    """Money in and out for one month. Amounts are whole rupees."""

    month: date  # first day of the month
    income: int
    expenses: int
    savings: int  # income - expenses, negative if you spent more than you earned
    savings_rate: float  # savings / income, 0.0 when there was no income


@dataclass(frozen=True)
class Rank:
    """A cultivation rank: a money goal with a deadline."""

    rank: int
    name: str
    target: int
    deadline: date
    kind: str  # 'net_worth', 'fund', 'recurring_revenue' or 'salary'


@dataclass(frozen=True)
class ScenarioInput:
    """Where a forecast starts: today's balance and a typical month. Amounts are whole rupees."""

    start: int  # balance today
    monthly_income: int
    category_expenses: dict[str, int]  # typical spending per category in a month
    annual_return: float = 0.0


@dataclass(frozen=True)
class ForecastEntry:
    """A saving prediction for one month, and what really happened once the month is over."""

    made_on: date
    for_month: date  # first day of the month
    predicted_saving: int
    actual_saving: int | None = None  # filled in after the month ends
    id: int | None = None  # set by the database when saved


def normalize_category(category: str) -> str:
    """Trim and lowercase a category, so 'Food' and 'food' count as the same one."""
    cleaned = category.strip().lower()
    if not cleaned:
        raise ValueError("Category cannot be blank.")
    return cleaned
