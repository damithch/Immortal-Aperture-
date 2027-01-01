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
    wallet: str | None = None  # wallet name; None for an expense your parents paid
    from_parents: bool = False  # income from your parents, or an expense they paid directly
    project: str | None = None  # client project this belongs to, free text

    @property
    def moves_my_money(self) -> bool:
        """False for an expense your parents paid directly: it never left your wallets."""
        return not (self.type == "expense" and self.from_parents)


@dataclass(frozen=True)
class Wallet:
    """Somewhere you keep money: cash, a bank account or a card.

    `opening_balance` is the balance on `opened_on`, before that day's spending. A card you
    owe on has a negative balance.
    """

    name: str
    kind: str  # 'cash', 'bank', 'card' or 'other'
    opening_balance: int
    opened_on: date
    is_default: bool = False  # used when a transaction names no wallet
    id: int | None = None


@dataclass(frozen=True)
class Transfer:
    """Money moved between two of your wallets, like an ATM withdrawal. Not income or spending."""

    date: date
    from_wallet: str
    to_wallet: str
    amount: int
    note: str | None = None
    id: int | None = None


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


def normalize_name(name: str) -> str:
    """Trim and lowercase a wallet name, so 'Cash' and 'cash' are the same wallet."""
    cleaned = name.strip().lower()
    if not cleaned:
        raise ValueError("Wallet name cannot be blank.")
    return cleaned


def normalize_project(project: str | None) -> str | None:
    """Trim a project name; a blank one means no project."""
    if project is None:
        return None
    return project.strip() or None


def normalize_category(category: str) -> str:
    """Trim and lowercase a category, so 'Food' and 'food' count as the same one."""
    cleaned = category.strip().lower()
    if not cleaned:
        raise ValueError("Category cannot be blank.")
    return cleaned
