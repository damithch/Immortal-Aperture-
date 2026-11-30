"""Integration tests: budget settings, bills, balances and the `today` report."""

from datetime import date

import psycopg

from aperture import db
from aperture.models import BalanceSnapshot, Bill, BudgetSettings, Transaction
from aperture.reports import today_report

TODAY = date(2001, 5, 10)


def test_today_report_matches_the_worked_example(conn: psycopg.Connection) -> None:
    db.insert_balance(conn, BalanceSnapshot(TODAY, 30_000))
    db.save_budget_settings(conn, BudgetSettings(100_000, 5_000, date(2001, 5, 20)))
    db.insert_bill(conn, Bill("rent", 15_000, 15))
    db.insert_transaction(conn, Transaction(TODAY, 1_500, "expense", "food"))

    assert today_report(conn, TODAY).splitlines() == [
        "Safe to spend today:  Rs 1,000",
        "Spent today:          Rs 1,500",
        "Runway:               20 days",
    ]


def test_today_report_asks_for_missing_setup(conn: psycopg.Connection) -> None:
    assert "set-balance" in today_report(conn, TODAY)

    db.insert_balance(conn, BalanceSnapshot(TODAY, 30_000))
    assert "set-budget" in today_report(conn, TODAY)

    db.save_budget_settings(conn, BudgetSettings(100_000, 5_000, TODAY))
    assert "isn't in the future" in today_report(conn, TODAY)

    db.save_budget_settings(conn, BudgetSettings(100_000, 5_000, date(2001, 5, 20)))
    assert "no spending yet" in today_report(conn, TODAY)


def test_saving_budget_settings_again_replaces_them(conn: psycopg.Connection) -> None:
    db.save_budget_settings(conn, BudgetSettings(1, 2, date(2001, 5, 20)))
    newer = BudgetSettings(100, 200, date(2001, 6, 20))
    db.save_budget_settings(conn, newer)

    assert db.get_budget_settings(conn) == newer


def test_latest_balance_prefers_newest_and_ignores_future(conn: psycopg.Connection) -> None:
    for day, amount in ((date(2001, 5, 9), 1), (TODAY, 2), (TODAY, 3), (date(2001, 5, 11), 4)):
        db.insert_balance(conn, BalanceSnapshot(day, amount))

    assert db.latest_balance(conn, TODAY) == BalanceSnapshot(TODAY, 3)


def test_inactive_bills_are_left_out(conn: psycopg.Connection) -> None:
    db.insert_bill(conn, Bill("rent", 15_000, 15))
    db.insert_bill(conn, Bill("old gym", 2_000, 5))
    conn.execute("UPDATE fixed_bills SET active = false WHERE name = %s", ("old gym",))

    assert db.list_active_bills(conn) == [Bill("rent", 15_000, 15)]
