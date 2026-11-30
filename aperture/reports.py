"""Text shared by the CLI and the MCP server, so both always give the same answer."""

from datetime import date, timedelta

import psycopg

from aperture import db, primeval
from aperture.models import Transaction


def format_transaction(transaction: Transaction) -> str:
    """Return one transaction as a line of text."""
    line = (
        f"#{transaction.id}  {transaction.date}  {transaction.type:<7}  "
        f"Rs {transaction.amount:>10,}  {transaction.category}"
    )
    return f"{line}  ({transaction.note})" if transaction.note else line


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
