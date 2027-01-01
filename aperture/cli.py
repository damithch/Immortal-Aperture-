"""Command line interface. Run with: python -m aperture.cli <command>"""

import argparse
import sys
from calendar import monthrange
from datetime import date, datetime

import psycopg

from aperture import db
from aperture.config import ConfigError
from aperture.models import (
    BalanceSnapshot,
    Bill,
    BudgetSettings,
    Rank,
    Transaction,
    Transfer,
    Wallet,
    normalize_category,
    normalize_name,
)
from aperture.reports import (
    add_wallet,
    forecasts_report,
    format_transaction,
    log_forecast,
    month_report,
    projects_report,
    ranks_report,
    save_transaction,
    today_report,
    transfer,
    wallets_report,
    year_report,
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
    add.add_argument("--wallet", type=normalize_name, help="default: your default wallet")
    add.add_argument(
        "--parents",
        action="store_true",
        help="income your parents gave you, or an expense they paid directly",
    )
    add.add_argument("--project", help="client project this belongs to")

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

    month = commands.add_parser("month", help="show a month's income, spending and savings")
    month.add_argument("--month", type=month_range, help="YYYY-MM, default this month")

    rank = commands.add_parser("add-rank", help="save a rank (a goal with a deadline)")
    rank.add_argument("rank", type=positive_int, help="rank number, 1 is the first")
    rank.add_argument("name")
    rank.add_argument("target", type=positive_int, help="whole rupees")
    rank.add_argument("deadline", type=date.fromisoformat, help="YYYY-MM-DD")
    rank.add_argument(
        "--kind", required=True, choices=["net_worth", "fund", "recurring_revenue", "salary"]
    )

    commands.add_parser("ranks", help="show your progress on every rank")

    commands.add_parser(
        "log-forecast", help="monthly job: fill in last month's actual, predict this month"
    )
    commands.add_parser("forecasts", help="show predicted and actual savings by month")

    wallet = commands.add_parser("add-wallet", help="save a wallet (cash, bank account, card)")
    wallet.add_argument("name", type=normalize_name)
    wallet.add_argument("kind", choices=["cash", "bank", "card", "other"])
    wallet.add_argument("balance", type=int, help="balance now in whole rupees, negative if owed")
    wallet.add_argument("--date", type=date.fromisoformat, help="YYYY-MM-DD, default today")
    wallet.add_argument("--default", action="store_true", help="use it when no wallet is named")

    move = commands.add_parser("transfer", help="move money between two of your wallets")
    move.add_argument("from_wallet", type=normalize_name)
    move.add_argument("to_wallet", type=normalize_name)
    move.add_argument("amount", type=positive_int, help="whole rupees")
    move.add_argument("--date", type=date.fromisoformat, help="YYYY-MM-DD, default today")
    move.add_argument("--note")

    commands.add_parser("wallets", help="show every wallet's balance")

    year = commands.add_parser("year", help="month by month: earned, parents, spent, saved")
    year.add_argument("--year", type=int, help="default this year")

    projects = commands.add_parser("projects", help="show income per client project")
    projects.add_argument("--year", type=int, help="default this year")
    return parser


def add_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Save the transaction described by `args` and return a confirmation."""
    transaction = Transaction(
        date=args.date or date.today(),
        amount=args.amount,
        type=args.type,
        category=args.category,
        kind=args.kind,
        engine=args.engine,
        note=args.note,
        wallet=args.wallet,
        from_parents=args.parents,
        project=args.project,
    )
    try:
        saved = save_transaction(conn, transaction)
    except ValueError as error:
        return f"Error: {error}"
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


def today_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Return today's budget report."""
    return today_report(conn, date.today())


def month_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Return the monthly summary for the chosen month."""
    start, _ = args.month or month_range(f"{date.today():%Y-%m}")
    return month_report(conn, start)


def add_rank_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Save a rank and return a confirmation."""
    db.save_rank(conn, Rank(args.rank, args.name, args.target, args.deadline, args.kind))
    return (
        f"Saved rank {args.rank}: {args.name}, Rs {args.target:,} ({args.kind}) by {args.deadline}."
    )


def ranks_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Return progress on every rank."""
    return ranks_report(conn, date.today())


def log_forecast_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Run the monthly forecast job and say what it did."""
    return log_forecast(conn, date.today())


def forecasts_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Return predicted and actual savings by month."""
    return forecasts_report(conn)


def add_wallet_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Save a wallet and return a confirmation."""
    wallet = Wallet(args.name, args.kind, args.balance, args.date or date.today(), args.default)
    try:
        return add_wallet(conn, wallet)
    except ValueError as error:
        return f"Error: {error}"


def transfer_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Move money between wallets and return a confirmation."""
    move = Transfer(
        args.date or date.today(), args.from_wallet, args.to_wallet, args.amount, args.note
    )
    try:
        return transfer(conn, move)
    except ValueError as error:
        return f"Error: {error}"


def wallets_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Return every wallet's balance."""
    return wallets_report(conn, date.today())


def year_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Return the month-by-month summary for a year."""
    return year_report(conn, args.year or date.today().year)


def projects_command(conn: psycopg.Connection, args: argparse.Namespace) -> str:
    """Return income per client project for a year."""
    return projects_report(conn, args.year or date.today().year)


COMMANDS = {
    "add": add_command,
    "list": list_command,
    "set-balance": set_balance_command,
    "set-budget": set_budget_command,
    "add-bill": add_bill_command,
    "today": today_command,
    "month": month_command,
    "add-rank": add_rank_command,
    "ranks": ranks_command,
    "log-forecast": log_forecast_command,
    "forecasts": forecasts_command,
    "add-wallet": add_wallet_command,
    "transfer": transfer_command,
    "wallets": wallets_command,
    "year": year_command,
    "projects": projects_command,
}


def main(argv: list[str] | None = None) -> None:
    """Read the command, run it against DATABASE_URL, and print the result."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "add" and args.type == "expense" and args.engine:
        parser.error("--engine is only for income")
    if args.command == "add" and args.parents and args.engine:
        parser.error("--engine is for your own income, not money from parents")

    try:
        with db.connect() as conn:
            result = COMMANDS[args.command](conn, args)
    except ConfigError as error:
        sys.exit(f"Error: {error}")
    print(result)


if __name__ == "__main__":
    main()
