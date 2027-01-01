"""Unit tests for wallets, money from parents and project tags (no database)."""

from datetime import date, timedelta

from aperture import ledger
from aperture.cicada import baseline_from_history
from aperture.models import Transaction, Transfer, Wallet
from aperture.primeval import average_daily_spend, balance_at_start_of, spent_today
from aperture.wallets import total_balance, wallet_balance, wallet_balances

TODAY = date(2001, 5, 10)
OPENED = date(2001, 5, 1)
CASH = Wallet("cash", "cash", 5_000, OPENED)
BANK = Wallet("bank", "bank", 50_000, OPENED)


def spend(day: date, amount: int, wallet: str | None = "cash", **extra) -> Transaction:
    return Transaction(
        day, amount, "expense", extra.pop("category", "food"), wallet=wallet, **extra
    )


def earn(day: date, amount: int, wallet: str | None = "bank", **extra) -> Transaction:
    return Transaction(day, amount, "income", extra.pop("category", "pay"), wallet=wallet, **extra)


def parents_paid(day: date, amount: int, category: str = "boarding") -> Transaction:
    return Transaction(day, amount, "expense", category, from_parents=True)


def test_an_expense_parents_paid_does_not_move_my_money() -> None:
    assert not parents_paid(TODAY, 20_000).moves_my_money
    assert earn(TODAY, 10_000, from_parents=True).moves_my_money
    assert spend(TODAY, 500).moves_my_money


def test_wallet_balance_applies_its_own_transactions_before_the_day() -> None:
    transactions = [
        spend(OPENED, 300),
        spend(TODAY - timedelta(days=1), 200),
        spend(TODAY, 999),  # today's spending isn't in "before today"
        spend(OPENED, 1_000, wallet="bank"),  # another wallet
        earn(OPENED, 2_000, wallet="cash"),
    ]

    assert wallet_balance(CASH, transactions, [], TODAY) == 5_000 - 300 - 200 + 2_000


def test_wallet_balance_ignores_transactions_before_it_was_opened() -> None:
    assert wallet_balance(CASH, [spend(OPENED - timedelta(days=1), 700)], [], TODAY) == 5_000


def test_transfers_move_money_between_wallets_without_changing_the_total() -> None:
    withdrawal = Transfer(OPENED, "bank", "cash", 10_000)

    balances = wallet_balances([CASH, BANK], [], [withdrawal], TODAY)

    assert balances == {"cash": 15_000, "bank": 40_000}
    assert total_balance(balances) == 55_000


def test_a_card_owed_on_counts_as_negative() -> None:
    card = Wallet("visa", "card", -3_000, OPENED)

    balances = wallet_balances([BANK, card], [spend(OPENED, 500, wallet="visa")], [], TODAY)

    assert total_balance(balances) == 50_000 - 3_500


def test_daily_budget_ignores_what_parents_paid_directly() -> None:
    transactions = [spend(TODAY, 400), parents_paid(TODAY, 20_000)]

    assert spent_today(transactions, TODAY) == 400
    assert average_daily_spend(transactions, TODAY, TODAY) == 400
    assert balance_at_start_of(TODAY + timedelta(days=1), 1_000, TODAY, transactions) == 600


def test_monthly_summary_counts_parents_money_as_income_but_not_what_they_paid() -> None:
    transactions = [
        earn(OPENED, 30_000, engine="side", project="cake shop site"),
        earn(OPENED, 15_000, from_parents=True),
        spend(OPENED, 5_000),
        parents_paid(OPENED, 20_000),
        parents_paid(OPENED, 3_000, category="food"),
    ]

    summary = ledger.monthly_summary(transactions, OPENED)

    assert (summary.income, summary.expenses, summary.savings) == (45_000, 5_000, 40_000)
    assert ledger.category_totals(transactions, OPENED) == {"food": 5_000}
    assert ledger.family_totals(transactions, OPENED) == (15_000, 23_000)
    assert ledger.parents_paid_by_category(transactions, OPENED) == {
        "boarding": 20_000,
        "food": 3_000,
    }
    assert ledger.income_by_source(transactions, OPENED) == {"side": 30_000, "parents": 15_000}


def test_income_by_project_adds_up_each_project_and_skips_untagged_income() -> None:
    transactions = [
        earn(OPENED, 30_000, project="cake shop site"),
        earn(TODAY, 20_000, project="cake shop site"),
        earn(TODAY, 50_000, project="dance site"),
        earn(TODAY, 100_000),
        spend(TODAY, 2_000, project="dance site"),  # a cost, not income
    ]

    assert ledger.income_by_project(transactions) == {
        "cake shop site": 50_000,
        "dance site": 50_000,
    }


def test_scenario_baseline_leaves_out_what_parents_paid() -> None:
    transactions = [earn(OPENED, 40_000), spend(OPENED, 10_000), parents_paid(OPENED, 20_000)]

    baseline = baseline_from_history(0, transactions, [OPENED])

    assert baseline is not None
    assert baseline.category_expenses == {"food": 10_000}
