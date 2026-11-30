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


def normalize_category(category: str) -> str:
    """Trim and lowercase a category, so 'Food' and 'food' count as the same one."""
    cleaned = category.strip().lower()
    if not cleaned:
        raise ValueError("Category cannot be blank.")
    return cleaned
