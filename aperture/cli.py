"""Command line interface. Run with: python -m aperture.cli <command>"""

import argparse
import sys
from calendar import monthrange
from datetime import date, datetime, timedelta

import psycopg

from aperture import db, primeval
from aperture.config import ConfigError
from aperture.models import (
    BalanceSnapshot,
    Bill,
    BudgetSettings,
    Transaction,
    normalize_category,
)


def positive_int(text: str) -> int:
    """Parse a whole number of rupees greater than zero."""
    value = int(text)
    if value <= 0:
        raise ValueError("Amount must be greater than zero.")
    return value


def zero_or_more(text: str) -> int:
    """Parse a whole number of rupees that may be zero."""
    value = int(text)
    if value < 0:
        raise ValueError("Amount cannot be negative.")
    return value


def due_day(text: str) -> int:
    """Parse a day of the month, 1 to 31."""
    value = int(text)
    if not 1 <= value <= 31:
        raise ValueError("Due day must be from 1 to 31.")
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

    balance = commands.add_parser("set-balance", help="save your balance before today's spending")
    balance.add_argument("amount", type=int, help="whole rupees")

    budget = commands.add_parser("set-budget", help="save your budget settings")
    budget.add_argument("--income", type=zero_or_more, required=True, help="monthly income")
    budget.add_argument("--savings", type=zero_or_more, required=True, help="savings target")
    budget.add_argument("--next-income", type=date.fromisoformat, required=True, help="YYYY-MM-DD")

    bill = commands.add_parser("add-bill", help="save a monthly bill")
    bill.add_argument("name")
    bill.add_argument("amount", type=positive_int, help="whole rupees")
    bill.add_argument("due_day", type=due_day, help="day of the month, 1 to 31")

    commands.add_parser("today", help="show what you can safely spend today")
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


def set_balance_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Save today's balance and return a confirmation."""
    db.insert_balance(conn, BalanceSnapshot(date=date.today(), amount=args.amount))
    return f"Saved balance Rs {args.amount:,} (before today's spending)."


def set_budget_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Save the budget settings and return a confirmation."""
    db.save_budget_settings(conn, BudgetSettings(args.income, args.savings, args.next_income))
    return (
        f"Saved budget: income Rs {args.income:,}, savings target Rs {args.savings:,}, "
        f"next income {args.next_income}."
    )


def add_bill_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Save a monthly bill and return a confirmation."""
    db.insert_bill(conn, Bill(args.name, args.amount, args.due_day))
    return f"Saved bill: {args.name}, Rs {args.amount:,}, due on day {args.due_day}."


def today_report(conn: psycopg.Connection, today: date) -> str:
    """Load the numbers, run the daily budget calculations and return the result as text."""
    snapshot = db.latest_balance(conn, today)
    settings = db.get_budget_settings(conn)
    if snapshot is None:
        return "No balance yet. Run set-balance first."
    if settings is None:
        return "No budget yet. Run set-budget first."
    if settings.next_income_date <= today:
        return (
            f"Your next income date ({settings.next_income_date}) isn't in the future. "
            "Run set-budget with the new date."
        )

    window_start = today - timedelta(days=primeval.SPEND_WINDOW_DAYS - 1)
    transactions = db.list_transactions(conn, min(snapshot.date, window_start), today)
    balance = primeval.balance_at_start_of(today, snapshot.amount, snapshot.date, transactions)
    bills = primeval.bills_due_between(db.list_active_bills(conn), today, settings.next_income_date)
    safe = primeval.safe_to_spend_today(
        balance, bills, settings.savings_target, (settings.next_income_date - today).days
    )
    spent = primeval.spent_today(transactions, today)
    average = primeval.average_daily_spend(transactions, db.first_transaction_date(conn), today)
    runway = primeval.runway_days(balance, average)
    return "\n".join(
        [
            f"Safe to spend today:  Rs {safe:,}",
            f"Spent today:          Rs {spent:,}",
            f"Runway:               {'no spending yet' if runway is None else f'{runway} days'}",
        ]
    )


def today_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Return today's budget report."""
    return today_report(conn, date.today())


COMMANDS = {
    "add": add_command,
    "list": list_command,
    "set-balance": set_balance_command,
    "set-budget": set_budget_command,
    "add-bill": add_bill_command,
    "today": today_command,
}


def main(argv: list[str] | None = None) -> None:
    """Read the command, run it against DATABASE_URL, and print the result."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "add" and args.type == "expense" and args.engine:
        parser.error("--engine is only for income")

    try:
        with db.connect() as conn:
            result = COMMANDS[args.command](conn, args)
    except ConfigError as error:
        sys.exit(f"Error: {error}")
    print(result)


if __name__ == "__main__":
    main()
