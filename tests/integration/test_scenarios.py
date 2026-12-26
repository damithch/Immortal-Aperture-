"""Integration tests: the scenarios report reads history and ranks from the database."""

from datetime import date

import psycopg

from aperture import db
from aperture.models import BalanceSnapshot, Rank, Transaction
from aperture.reports import scenarios_report

TODAY = date(2001, 6, 15)


def add_history(conn: psycopg.Connection) -> None:
    db.insert_balance(conn, BalanceSnapshot(date(2001, 6, 1), 100_000))
    for month in (3, 4, 5):  # income 175,000, rent 75,000, food 40,000 each month
        db.insert_transaction(conn, Transaction(date(2001, month, 1), 175_000, "income", "pay"))
        db.insert_transaction(conn, Transaction(date(2001, month, 2), 75_000, "expense", "rent"))
        db.insert_transaction(conn, Transaction(date(2001, month, 9), 40_000, "expense", "food"))


def test_scenarios_report_against_the_next_rank(conn: psycopg.Connection) -> None:
    add_history(conn)
    db.save_rank(conn, Rank(1, "Foundation", 1_000_000, date(2003, 1, 1), "fund"))
    scenarios = {
        "raise": {"income_change": 50_000},
        "less food": {"expense_cut_pct": 0.5, "category": "food"},
    }

    assert scenarios_report(conn, scenarios, TODAY, months=12).splitlines() == [
        "Target: Rank 1 (Foundation), Rs 1,000,000. Starting from Rs 100,000, over 12 months.",
        "Typical month: income Rs 175,000, spending Rs 115,000.",
        "",
        "  baseline         Rs      820,000  not within 12 months",
        "  raise            Rs    1,420,000  reaches it in month 9",
        "  less food        Rs    1,060,000  reaches it in month 12",
    ]


def test_scenarios_report_with_a_target_amount(conn: psycopg.Connection) -> None:
    add_history(conn)

    report = scenarios_report(conn, {}, TODAY, months=2, target=50_000)

    assert report.splitlines()[0] == "Target: Rs 50,000. Starting from Rs 100,000, over 2 months."
    assert "already reached" in report


def test_scenarios_report_needs_history(conn: psycopg.Connection) -> None:
    db.insert_balance(conn, BalanceSnapshot(date(2001, 6, 1), 100_000))

    assert "no typical month yet" in scenarios_report(conn, {}, TODAY, target=1)
