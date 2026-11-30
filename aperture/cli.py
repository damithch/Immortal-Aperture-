"""Command line interface. Run with: python -m aperture.cli <command>"""

import argparse
import sys
from calendar import monthrange
from datetime import date, datetime

import psycopg

from aperture import db
from aperture.config import ConfigError
from aperture.models import Transaction, normalize_category


def positive_int(text: str) -> int:
    """Parse a whole number of rupees greater than zero."""
    value = int(text)
    if value <= 0:
        raise ValueError("Amount must be greater than zero.")
    return value


def month_range(text: str) -> tuple[date, date]:
    """Turn '2026-12' into the first and last day of that month."""
    first = datetime.strptime(text, "%Y-%m").date()
    return first, first.replace(day=monthrange(first.year, first.month)[1])


def format_transaction(transaction: Transaction) -> str:
    """Return one transaction as a line of text."""
    line = (
        f"#{transaction.id}  {transaction.date}  {transaction.type:<7}  "
        f"Rs {transaction.amount:>10,}  {transaction.category}"
    )
    return f"{line}  ({transaction.note})" if transaction.note else line


def build_parser() -> argparse.ArgumentParser:
    """Describe the commands and their options."""
    parser = argparse.ArgumentParser(prog="aperture")
    commands = parser.add_subparsers(dest="command", required=True)

    add = commands.add_parser("add", help="save an income or expense")
    add.add_argument("type", choices=["income", "expense"])
    add.add_argument("amount", type=positive_int, help="whole rupees")
    add.add_argument("category", type=normalize_category)
    add.add_argument("--date", type=date.fromisoformat, help="YYYY-MM-DD, default today")
    add.add_argument("--kind", choices=["fixed", "variable"])
    add.add_argument("--engine", choices=["salary", "side", "ownership"], help="income only")
    add.add_argument("--note")

    show = commands.add_parser("list", help="show a month's transactions")
    show.add_argument("--month", type=month_range, help="YYYY-MM, default this month")
    return parser


def add_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Save the transaction described by `args` and return a confirmation."""
    saved = db.insert_transaction(
        conn,
        Transaction(
            date=args.date or date.today(),
            amount=args.amount,
            type=args.type,
            category=args.category,
            kind=args.kind,
            engine=args.engine,
            note=args.note,
        ),
    )
    return f"Saved {format_transaction(saved)}"


def list_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Return the transactions for the chosen month, one per line."""
    start, end = args.month or month_range(f"{date.today():%Y-%m}")
    transactions = db.list_transactions(conn, start, end)
    if not transactions:
        return f"No transactions in {start:%Y-%m}."
    return "\n".join(format_transaction(transaction) for transaction in transactions)


def main(argv: list[str] | None = None) -> None:
    """Read the command, run it against DATABASE_URL, and print the result."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "add" and args.type == "expense" and args.engine:
        parser.error("--engine is only for income")

    command = {"add": add_command, "list": list_command}[args.command]
    try:
        with db.connect() as conn:
            result = command(conn, args)
    except ConfigError as error:
        sys.exit(f"Error: {error}")
    print(result)


if __name__ == "__main__":
    main()
