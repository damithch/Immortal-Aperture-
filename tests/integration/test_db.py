"""Integration tests: saving and reading transactions in the Neon `test` branch."""

from datetime import date

import psycopg
import pytest

from aperture.cli import add_command, build_parser, list_command
from aperture.db import insert_transaction, list_transactions
from aperture.models import Transaction


def make_expense(day: date, amount: int = 1_500) -> Transaction:
    return Transaction(date=day, amount=amount, type="expense", category="food")


def test_saved_transaction_can_be_read_back(conn: psycopg.Connection) -> None:
    saved = insert_transaction(
        conn,
        Transaction(
            date=date(2001, 5, 10),
            amount=50_000,
            type="income",
            category="  Client ",
            kind="variable",
            engine="side",
            note="it's a quote; nothing breaks",
        ),
    )

    assert saved.id is not None
    assert saved.amount == 50_000
    assert saved.category == "client"
    assert saved.note == "it's a quote; nothing breaks"
    assert list_transactions(conn, date(2001, 5, 1), date(2001, 5, 31)) == [saved]


def test_list_includes_both_end_dates_in_order(conn: psycopg.Connection) -> None:
    for day in (date(2001, 5, 31), date(2001, 4, 30), date(2001, 5, 1), date(2001, 6, 1)):
        insert_transaction(conn, make_expense(day))

    found = list_transactions(conn, date(2001, 5, 1), date(2001, 5, 31))

    assert [transaction.date for transaction in found] == [date(2001, 5, 1), date(2001, 5, 31)]


def test_database_rejects_zero_amount(conn: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        insert_transaction(conn, make_expense(date(2001, 5, 1), amount=0))


def test_cli_add_shows_up_in_list(conn: psycopg.Connection) -> None:
    parser = build_parser()
    add_args = ["add", "expense", "1500", "Food", "--date", "2001-05-10", "--note", "lunch"]

    added = add_command(conn, parser.parse_args(add_args))
    listed = list_command(conn, parser.parse_args(["list", "--month", "2001-05"]))

    assert added == f"Saved {listed}"
    assert "1,500  food  (lunch)" in listed


def test_cli_list_empty_month(conn: psycopg.Connection) -> None:
    args = build_parser().parse_args(["list", "--month", "2001-05"])

    assert list_command(conn, args) == "No transactions in 2001-05."
