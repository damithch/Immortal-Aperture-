"""What-if scenarios (Spring Autumn Cicada). Pure functions: no database, just values in and
answers out."""

from datetime import date

from aperture.ledger import in_month
from aperture.models import ScenarioInput, Transaction, normalize_category

OVERRIDE_KEYS = {"income_change", "from_month", "expense_cut_pct", "category"}
BASELINE = "baseline"


def validate_overrides(overrides: dict) -> dict:
    """Check one scenario's overrides and return them cleaned up. Raise ValueError if wrong.

    income_change: rupees added to (or, if negative, taken from) monthly income.
    expense_cut_pct: share of spending cut, from 0 to 1 (0.2 means 20%).
    category: cut only this category's spending (needs expense_cut_pct).
    from_month: the month the changes start, 1 for the first month (the default).
    """
    unknown = set(overrides) - OVERRIDE_KEYS
    if unknown:
        raise ValueError(f"Unknown override: {', '.join(sorted(unknown))}.")
    cleaned = dict(overrides)
    change = cleaned.get("income_change", 0)
    if not isinstance(change, int) or isinstance(change, bool):
        raise ValueError("income_change must be whole rupees.")
    start = cleaned.get("from_month", 1)
    if not isinstance(start, int) or isinstance(start, bool) or start < 1:
        raise ValueError("from_month must be a whole number, 1 or more.")
    cut = cleaned.get("expense_cut_pct", 0.0)
    if not isinstance(cut, int | float) or isinstance(cut, bool) or not 0 <= cut <= 1:
        raise ValueError("expense_cut_pct must be from 0 to 1, like 0.2 for 20%.")
    if "category" in cleaned:
        if "expense_cut_pct" not in cleaned:
            raise ValueError("category only works together with expense_cut_pct.")
        if not isinstance(cleaned["category"], str):
            raise ValueError("category must be text.")
        cleaned["category"] = normalize_category(cleaned["category"])
    return cleaned


def monthly_saving(baseline: ScenarioInput, overrides: dict, month: int) -> int:
    """Income minus spending in `month` (1 is the first month), with the overrides applied."""
    income = baseline.monthly_income
    expenses = dict(baseline.category_expenses)
    if month >= overrides.get("from_month", 1):
        income += overrides.get("income_change", 0)
        cut = overrides.get("expense_cut_pct", 0.0)
        category = overrides.get("category")
        for name, amount in expenses.items():
            if category is None or name == category:
                expenses[name] = round(amount * (1 - cut))
    return income - sum(expenses.values())


def run_scenario(baseline: ScenarioInput, overrides: dict, months: int) -> list[int]:
    """Same forecast with overrides applied, e.g.
    {'income_change': 50_000, 'from_month': 6} or {'expense_cut_pct': 0.2, 'category': 'food'}.

    Returns the balance at the end of each month, like wisdom.project_balance.
    """
    overrides = validate_overrides(overrides)
    rate = baseline.annual_return / 12
    balance = baseline.start
    balances = []
    for month in range(1, months + 1):
        balance = round(balance * (1 + rate) + monthly_saving(baseline, overrides, month))
        balances.append(balance)
    return balances


def first_month_at_target(start: int, balances: list[int], target: int) -> int | None:
    """The first month the balance reaches `target` (0 if it already has), or None if it
    doesn't within the forecast."""
    if start >= target:
        return 0
    return next((month for month, b in enumerate(balances, 1) if b >= target), None)


def compare_scenarios(
    baseline: ScenarioInput, scenarios: dict[str, dict], target: int, months: int
) -> list[dict]:
    """Per scenario: final balance, months to target.

    The first row is always the baseline (no changes), so every scenario can be compared
    with it. months_to_target is None when the target isn't reached within `months`.
    """
    if BASELINE in scenarios:
        raise ValueError(f"'{BASELINE}' is the name of the unchanged forecast; pick another.")
    rows = []
    for name, overrides in {BASELINE: {}, **scenarios}.items():
        balances = run_scenario(baseline, overrides, months)
        rows.append(
            {
                "name": name,
                "final_balance": balances[-1] if balances else baseline.start,
                "months_to_target": first_month_at_target(baseline.start, balances, target),
            }
        )
    return rows


def baseline_from_history(
    start: int, transactions: list[Transaction], months: list[date], annual_return: float = 0.0
) -> ScenarioInput | None:
    """Build a typical month from the average of `months` that have transactions.

    Returns None if none of them do.
    """
    active = [m for m in months if any(in_month(t, m) for t in transactions)]
    if not active:
        return None
    counted = [t for t in transactions if t.moves_my_money and any(in_month(t, m) for m in active)]
    income = sum(t.amount for t in counted if t.type == "income")
    totals: dict[str, int] = {}
    for t in counted:
        if t.type == "expense":
            totals[t.category] = totals.get(t.category, 0) + t.amount
    return ScenarioInput(
        start=start,
        monthly_income=income // len(active),
        category_expenses={name: total // len(active) for name, total in totals.items()},
        annual_return=annual_return,
    )
