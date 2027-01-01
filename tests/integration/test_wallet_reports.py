"""Integration tests: wallets, transfers, money from parents and project income."""

from datetime import date

import psycopg
import pytest

from aperture import db
from aperture.models import BudgetSettings, Transaction, Transfer, Wallet
from aperture.reports import (
    add_wallet,
    current_balance,
    month_report,
    projects_report,
    save_transaction,
    today_report,
    transfer,
    wallets_report,
    year_report,
)

OPENED = date(2001, 5, 1)
TODAY = date(2001, 5, 10)


def setup_wallets(conn: psycopg.Connection) -> None:
    add_wallet(conn, Wallet("Bank", "bank", 50_000, OPENED))
    add_wallet(conn, Wallet("cash", "cash", 5_000, OPENED))


def test_first_wallet_is_the_default_and_names_are_unique(conn: psycopg.Connection) -> None:
    setup_wallets(conn)

    assert db.default_wallet(conn).name == "bank"
    with pytest.raises(ValueError, match="already have"):
        add_wallet(conn, Wallet("BANK", "bank", 0, OPENED))


def test_making_another_wallet_the_default_replaces_the_old_one(
    conn: psycopg.Connection,
) -> None:
    setup_wallets(conn)
    add_wallet(conn, Wallet("visa", "card", -2_000, OPENED, is_default=True))

    assert db.default_wallet(conn).name == "visa"
    assert [w.name for w in db.list_wallets(conn) if w.is_default] == ["visa"]


def test_transactions_go_to_the_default_wallet_unless_one_is_named(
    conn: psycopg.Connection,
) -> None:
    setup_wallets(conn)

    to_default = save_transaction(conn, Transaction(OPENED, 100, "expense", "food"))
    to_cash = save_transaction(conn, Transaction(OPENED, 200, "expense", "food", wallet="Cash"))

    assert (to_default.wallet, to_cash.wallet) == ("bank", "cash")


def test_save_transaction_refuses_what_does_not_fit(conn: psycopg.Connection) -> None:
    setup_wallets(conn)

    with pytest.raises(ValueError, match="No wallet"):
        save_transaction(conn, Transaction(OPENED, 100, "expense", "food", wallet="purse"))
    with pytest.raises(ValueError, match="no wallet"):
        save_transaction(
            conn,
            Transaction(OPENED, 100, "expense", "boarding", wallet="cash", from_parents=True),
        )
    with pytest.raises(ValueError, match="engine"):
        save_transaction(
            conn, Transaction(OPENED, 100, "income", "pay", engine="side", from_parents=True)
        )


def test_wallet_balances_follow_transactions_and_transfers(conn: psycopg.Connection) -> None:
    setup_wallets(conn)
    save_transaction(conn, Transaction(OPENED, 1_000, "expense", "food", wallet="cash"))
    save_transaction(conn, Transaction(OPENED, 20_000, "expense", "boarding", from_parents=True))
    transfer(conn, Transfer(OPENED, "bank", "cash", 10_000))

    report = wallets_report(conn, TODAY)

    assert "bank" in report and "40,000" in report
    assert "cash" in report and "14,000" in report
    assert "54,000" in report
    assert current_balance(conn, TODAY) == 54_000


def test_transfer_refuses_unknown_or_same_wallets(conn: psycopg.Connection) -> None:
    setup_wallets(conn)

    with pytest.raises(ValueError, match="No wallet"):
        transfer(conn, Transfer(OPENED, "bank", "purse", 100))
    with pytest.raises(ValueError, match="different"):
        transfer(conn, Transfer(OPENED, "bank", "Bank", 100))


def test_today_uses_the_wallet_total(conn: psycopg.Connection) -> None:
    setup_wallets(conn)
    db.save_budget_settings(conn, BudgetSettings(100_000, 5_000, date(2001, 5, 20)))
    save_transaction(conn, Transaction(TODAY, 20_000, "expense", "boarding", from_parents=True))
    save_transaction(conn, Transaction(TODAY, 500, "expense", "food", wallet="cash"))

    lines = today_report(conn, TODAY).splitlines()

    assert lines[0] == "Safe to spend today:  Rs 5,000"  # (55,000 - 5,000) // 10 days
    assert lines[1] == "Spent today:          Rs 500"  # parents' payment left out
    assert lines[3] == "Balance this morning: Rs 55,000 across 2 wallet(s)"


def test_month_report_shows_sources_parents_and_projects(conn: psycopg.Connection) -> None:
    setup_wallets(conn)
    save_transaction(
        conn, Transaction(OPENED, 30_000, "income", "client", engine="side", project="dance site")
    )
    save_transaction(conn, Transaction(OPENED, 15_000, "income", "allowance", from_parents=True))
    save_transaction(conn, Transaction(OPENED, 5_000, "expense", "food"))
    save_transaction(conn, Transaction(OPENED, 20_000, "expense", "boarding", from_parents=True))

    report = month_report(conn, OPENED)

    assert "Expenses:  Rs      5,000" in report
    assert "side income    Rs     30,000" in report
    assert "from parents   Rs     15,000" in report
    assert "boarding       Rs     20,000" in report
    assert "Full cost of living (you + parents): Rs 25,000" in report
    assert "Parents' support this month: Rs 35,000" in report
    assert "dance site     Rs     30,000" in report


def test_year_and_project_reports(conn: psycopg.Connection) -> None:
    save_transaction(conn, Transaction(OPENED, 30_000, "income", "client", project="dance site"))
    save_transaction(conn, Transaction(OPENED, 15_000, "income", "allowance", from_parents=True))
    save_transaction(conn, Transaction(OPENED, 5_000, "expense", "food"))
    save_transaction(conn, Transaction(OPENED, 20_000, "expense", "boarding", from_parents=True))

    year = year_report(conn, 2001).splitlines()
    projects = projects_report(conn, 2001)

    assert year[2].split() == ["2001-05", "30,000", "15,000", "5,000", "20,000", "40,000"]
    assert "dance site" in projects and "30,000" in projects
    assert "No project income in 2002" in projects_report(conn, 2002)
    assert year_report(conn, 2002) == "No transactions in 2002."
