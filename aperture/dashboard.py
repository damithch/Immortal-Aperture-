"""Numbers for the web dashboard, as plain dicts ready to send as JSON.

Same job as reports.py: load from db, call the pure functions, return the result. reports.py
turns results into text for the CLI and the MCP server; this module keeps them as numbers so
the web page can draw them. The maths still lives only in primeval, ledger, wallets, wisdom.

Dates go out as YYYY-MM-DD text and amounts as whole rupees.
"""

from calendar import monthrange
from datetime import date, timedelta

import psycopg

from aperture import db, ledger, primeval, reports, wisdom
from aperture.models import Transaction, Transfer

WEEK_DAYS = 7
QUICK_COUNT = 4
RECENT_TRANSFERS = 8


def transaction_dict(t: Transaction) -> dict:
    """One transaction as JSON-ready values."""
    return {
        "id": t.id,
        "date": t.date.isoformat(),
        "type": t.type,
        "amount": t.amount,
        "category": t.category,
        "wallet": t.wallet,
        "from_parents": t.from_parents,
        "project": t.project,
        "note": t.note,
    }


def transfer_dict(t: Transfer) -> dict:
    """One transfer as JSON-ready values."""
    return {
        "date": t.date.isoformat(),
        "from": t.from_wallet,
        "to": t.to_wallet,
        "amount": t.amount,
        "note": t.note,
    }


def quick_picks(transactions: list[Transaction], count: int = QUICK_COUNT) -> list[dict]:
    """Your most-used spending categories, each with the amount you last spent on it.

    Pure: feeds the "tap to log" buttons. Most used first; ties go to the most recent.
    """
    seen: dict[str, dict] = {}
    for t in sorted(transactions, key=lambda t: (t.date, t.id or 0)):
        if t.type == "expense" and t.moves_my_money:
            pick = seen.setdefault(t.category, {"category": t.category, "uses": 0})
            pick["uses"] += 1
            pick["amount"] = t.amount
            pick["last"] = t.date
    picks = sorted(seen.values(), key=lambda p: (-p["uses"], -p["last"].toordinal()))
    return [{"category": p["category"], "amount": p["amount"]} for p in picks[:count]]


def today_data(conn: psycopg.Connection, today: date) -> dict:
    """The Today screen: the daily budget, today's entries, the last 7 days, quick picks."""
    window_start = today - timedelta(days=primeval.SPEND_WINDOW_DAYS - 1)
    recent = db.list_transactions(conn, window_start, today)
    week = [today - timedelta(days=n) for n in range(WEEK_DAYS - 1, -1, -1)]

    numbers = reports.today_numbers(conn, today)
    budget = None
    if not isinstance(numbers, str):
        budget = {
            "safe_to_spend": numbers.safe_to_spend,
            "spent": numbers.spent,
            "left": max(0, numbers.safe_to_spend - numbers.spent),
            "runway_days": numbers.runway,
            "balance": numbers.balance,
            "wallet_count": numbers.wallet_count,
            "next_income_date": numbers.next_income_date.isoformat(),
            "days_until_income": (numbers.next_income_date - today).days,
        }
    todays = [t for t in recent if t.date == today]
    return {
        "date": today.isoformat(),
        "budget": budget,
        "message": numbers if isinstance(numbers, str) else None,
        "entries": [transaction_dict(t) for t in sorted(todays, key=lambda t: -(t.id or 0))],
        "week": [
            {"date": day.isoformat(), "spent": primeval.spent_today(recent, day)} for day in week
        ],
        "quick": quick_picks(recent),
        "wallets": [w.name for w in db.list_wallets(conn)],
    }


def wallets_data(conn: psycopg.Connection, today: date) -> dict:
    """The Wallets screen: each wallet's balance at the end of today, and recent transfers."""
    all_wallets = db.list_wallets(conn)
    balances = reports.wallet_balances_before(conn, today + timedelta(days=1))
    if balances is None:
        return {"wallets": [], "total": None, "transfers": []}
    transfers = db.list_transfers(conn, today - timedelta(days=60), today)
    return {
        "wallets": [
            {
                "name": w.name,
                "kind": w.kind,
                "balance": balances[w.name],
                "is_default": w.is_default,
            }
            for w in all_wallets
        ],
        "total": sum(balances.values()),
        "transfers": [transfer_dict(t) for t in reversed(transfers)][:RECENT_TRANSFERS],
    }


def month_data(conn: psycopg.Connection, month: date) -> dict:
    """The Money in and Summary screens for one month: where money came from and went."""
    first = ledger.first_of_month(month)
    last = first.replace(day=monthrange(first.year, first.month)[1])
    transactions = db.list_transactions(conn, first, last)
    summary = ledger.monthly_summary(transactions, first)
    given, paid = ledger.family_totals(transactions, first)
    return {
        "month": first.strftime("%Y-%m"),
        "has_data": bool(transactions),
        "income": summary.income,
        "own_income": summary.income - given,
        "expenses": summary.expenses,
        "savings": summary.savings,
        "savings_rate": summary.savings_rate,
        "categories": ledger.category_totals(transactions, first),
        "sources": ledger.income_by_source(transactions, first),
        "parents_gave": given,
        "parents_paid": paid,
        "parents_paid_by_category": ledger.parents_paid_by_category(transactions, first),
        "cost_of_living": summary.expenses + paid,
        "projects": ledger.income_by_project(transactions),
    }


def year_data(conn: psycopg.Connection, year: int) -> dict:
    """The Summary screen's year view: one row per month that has transactions."""
    transactions = db.list_transactions(conn, date(year, 1, 1), date(year, 12, 31))
    rows = []
    for number in range(1, 13):
        month = date(year, number, 1)
        if not any(ledger.in_month(t, month) for t in transactions):
            continue
        summary = ledger.monthly_summary(transactions, month)
        given, paid = ledger.family_totals(transactions, month)
        rows.append(
            {
                "month": month.strftime("%Y-%m"),
                "earned": summary.income - given,
                "parents_gave": given,
                "spent": summary.expenses,
                "parents_paid": paid,
                "saved": summary.savings,
            }
        )
    keys = ["earned", "parents_gave", "spent", "parents_paid", "saved"]
    return {
        "year": year,
        "months": rows,
        "totals": {key: sum(row[key] for row in rows) for key in keys},
        "projects": ledger.income_by_project(transactions),
    }


def goals_data(conn: psycopg.Connection, today: date) -> dict:
    """The Goals screen: every rank with its progress, and what the forecast slider starts at."""
    balance = reports.current_balance(conn, today)
    annual_return = db.get_assumption(conn, "annual_return") or 0.0
    ranks = []
    for rank in db.list_ranks(conn):
        item = {
            "rank": rank.rank,
            "name": rank.name,
            "kind": rank.kind,
            "kind_text": reports.KIND_TEXT[rank.kind],
            "target": rank.target,
            "deadline": rank.deadline.isoformat(),
            "is_balance": rank.kind in wisdom.BALANCE_KINDS,
            "current": None,
            "status": None,
            "needed_monthly": None,
        }
        values = reports.rank_values(conn, rank, today, balance)
        if values is not None:
            current, start_value, start_date = values
            item["current"] = current
            item["status"] = wisdom.rank_status(rank, current, start_value, start_date, today)
            months_left = wisdom.months_between(today, rank.deadline)
            if item["is_balance"] and current < rank.target and months_left > 0:
                item["needed_monthly"] = wisdom.required_monthly_saving(
                    current, rank.target, months_left, annual_return
                )
        ranks.append(item)
    return {
        "balance": balance,
        "monthly_saving": reports.monthly_saving_estimate(conn, today),
        "annual_return": annual_return,
        "ranks": ranks,
    }


def add_months(day: date, months: int) -> date:
    """The first of the month `months` after `day`'s month."""
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def forecast_data(conn: psycopg.Connection, today: date, saving: int, rank_number: int) -> dict:
    """The Goals slider: when saving `saving` a month reaches a balance rank.

    Uses wisdom.months_to_target, the same forecast as cost_to_goal.
    """
    balance = reports.current_balance(conn, today)
    if balance is None:
        return {"message": "No balance yet. Add a wallet first."}
    rank = next((r for r in db.list_ranks(conn) if r.rank == rank_number), None)
    if rank is None or rank.kind not in wisdom.BALANCE_KINDS:
        return {"message": f"Rank {rank_number} isn't a net worth or fund goal."}
    annual_return = db.get_assumption(conn, "annual_return") or 0.0
    months = wisdom.months_to_target(balance, saving, rank.target, annual_return)
    result = {
        "saving": saving,
        "target": rank.target,
        "deadline": rank.deadline.isoformat(),
        "annual_return": annual_return,
        "months": months,
        "reach_month": None,
        "months_late": None,
    }
    if months is not None:
        result["reach_month"] = add_months(today, months).strftime("%Y-%m")
        result["months_late"] = months - wisdom.months_between(today, rank.deadline)
    return result
