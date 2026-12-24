"""Integration tests: the `month` report reads the right month from the database."""

from datetime import date

import psycopg

from aperture import db
from aperture.models import Transaction
from aperture.reports import month_report


def test_month_report_matches_the_worked_example(conn: psycopg.Connection) -> None:
    db.insert_transaction(conn, Transaction(date(2001, 5, 1), 175_000, "income", "pay"))
    db.insert_transaction(conn, Transaction(date(2001, 5, 3), 100_000, "expense", "rent"))
    db.insert_transaction(conn, Transaction(date(2001, 5, 31), 15_000, "expense", "food"))
    db.insert_transaction(conn, Transaction(date(2001, 6, 1), 9_999, "expense", "food"))

    assert month_report(conn, date(2001, 5, 20)).splitlines() == [
        "Month:     2001-05",
        "Income:    Rs    175,000",
        "Expenses:  Rs    115,000",
        "Savings:   Rs     60,000  (34.3% of income)",
        "",
        "Spending by category:",
        "  rent           Rs    100,000",
        "  food           Rs     15,000",
    ]


def test_month_report_for_an_empty_month(conn: psycopg.Connection) -> None:
    assert month_report(conn, date(2001, 5, 1)) == "No transactions in 2001-05."
