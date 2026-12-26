"""Text shared by the CLI and the MCP server, so both always give the same answer."""

from calendar import monthrange
from datetime import date, timedelta

import psycopg

from aperture import cicada, db, ledger, primeval, wisdom
from aperture.models import ForecastEntry, Rank, Transaction

STATUS_TEXT = {"ahead": "ahead", "on_track": "on track", "behind": "behind"}
KIND_TEXT = {
    "net_worth": "net worth",
    "fund": "fund",
    "recurring_revenue": "side income, last 30 days",
    "salary": "salary, last 30 days",
}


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


def month_report(conn: psycopg.Connection, month: date) -> str:
    """Load one month's transactions, run the ledger calculations and return the result as text."""
    first = ledger.first_of_month(month)
    last = first.replace(day=monthrange(first.year, first.month)[1])
    transactions = db.list_transactions(conn, first, last)
    if not transactions:
        return f"No transactions in {first:%Y-%m}."

    summary = ledger.monthly_summary(transactions, first)
    lines = [
        f"Month:     {first:%Y-%m}",
        f"Income:    Rs {summary.income:>10,}",
        f"Expenses:  Rs {summary.expenses:>10,}",
        f"Savings:   Rs {summary.savings:>10,}  ({summary.savings_rate:.1%} of income)",
    ]
    totals = ledger.category_totals(transactions, first)
    if totals:
        lines += ["", "Spending by category:"]
        lines += [f"  {category:<14} Rs {amount:>10,}" for category, amount in totals.items()]
    return "\n".join(lines)


def current_balance(conn: psycopg.Connection, today: date) -> int | None:
    """Balance at the end of `today`: the newest snapshot plus everything logged since."""
    snapshot = db.latest_balance(conn, today)
    if snapshot is None:
        return None
    transactions = db.list_transactions(conn, snapshot.date, today)
    return primeval.balance_at_start_of(
        today + timedelta(days=1), snapshot.amount, snapshot.date, transactions
    )


def monthly_saving_estimate(conn: psycopg.Connection, today: date) -> int | None:
    """Average savings over the last 3 full months that have transactions.

    Falls back to the savings target from set-budget, or None if there's neither.
    """
    months = ledger.previous_months(today, 3)
    transactions = db.list_transactions(
        conn, months[0], ledger.first_of_month(today) - timedelta(days=1)
    )
    savings = [
        ledger.monthly_summary(transactions, month).savings
        for month in months
        if any(ledger.in_month(t, month) for t in transactions)
    ]
    if savings:
        return wisdom.average_saving(savings)
    settings = db.get_budget_settings(conn)
    return None if settings is None else settings.savings_target


def rank_values(
    conn: psycopg.Connection, rank: Rank, today: date, balance: int | None
) -> tuple[int, int, date] | None:
    """Return (current value, start value, start date) for a rank, or None without a balance.

    Balance ranks start from your first balance snapshot. Income ranks start from 0 on the
    day you logged your first transaction.
    """
    if rank.kind in wisdom.BALANCE_KINDS:
        first = db.earliest_balance(conn)
        if balance is None or first is None:
            return None
        return balance, first.amount, first.date

    window_start = today - timedelta(days=wisdom.REVENUE_WINDOW_DAYS - 1)
    transactions = db.list_transactions(conn, window_start, today)
    current = wisdom.income_last_30_days(transactions, wisdom.INCOME_KINDS[rank.kind], today)
    return current, 0, db.first_transaction_date(conn) or today


def ranks_report(conn: psycopg.Connection, today: date) -> str:
    """Show every rank with its progress, status, and the monthly saving it needs."""
    ranks = db.list_ranks(conn)
    if not ranks:
        return "No ranks yet. Add one with add-rank."

    balance = current_balance(conn, today)
    annual_return = db.get_assumption(conn, "annual_return") or 0.0
    blocks = []
    for rank in ranks:
        head = f"Rank {rank.rank}  {rank.name} ({KIND_TEXT[rank.kind]})"
        values = rank_values(conn, rank, today, balance)
        if values is None:
            blocks.append(f"{head}\n  No balance yet. Run set-balance first.")
            continue

        current, start_value, start_date = values
        status = wisdom.rank_status(rank, current, start_value, start_date, today)
        lines = [
            head,
            f"  Rs {current:,} of Rs {rank.target:,} ({current / rank.target:.0%}), "
            f"{STATUS_TEXT[status]}, due {rank.deadline}",
        ]
        months_left = wisdom.months_between(today, rank.deadline)
        if rank.kind in wisdom.BALANCE_KINDS and current < rank.target and months_left > 0:
            needed = wisdom.required_monthly_saving(
                current, rank.target, months_left, annual_return
            )
            lines.append(f"  Save Rs {needed:,} a month to reach it in time.")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def savings_rank(conn: psycopg.Connection, balance: int, rank_number: int | None) -> Rank | str:
    """Return the rank numbered `rank_number`, or else the first net worth or fund rank not
    reached yet. Returns a message instead when there's no such savings rank."""
    ranks = db.list_ranks(conn)
    if rank_number is not None:
        rank = next((r for r in ranks if r.rank == rank_number), None)
        if rank is None:
            return f"There is no rank {rank_number}."
        if rank.kind not in wisdom.BALANCE_KINDS:
            return (
                f"Rank {rank.rank} ({rank.name}) tracks {KIND_TEXT[rank.kind]}, "
                "so spending and saving don't move it."
            )
        return rank
    rank = next((r for r in ranks if r.kind in wisdom.BALANCE_KINDS and r.target > balance), None)
    return rank or "No net worth or fund rank left to reach. Add one with add-rank."


def cost_to_goal_report(
    conn: psycopg.Connection, amount: int, today: date, rank_number: int | None = None
) -> str:
    """Say how many days spending `amount` today delays a savings rank.

    Uses the rank given, or else the first net worth or fund rank you haven't reached yet.
    """
    balance = current_balance(conn, today)
    if balance is None:
        return "No balance yet. Run set-balance first."

    rank = savings_rank(conn, balance, rank_number)
    if isinstance(rank, str):
        return rank

    saving = monthly_saving_estimate(conn, today)
    if saving is None:
        return "No savings history or budget yet. Run set-budget first."
    annual_return = db.get_assumption(conn, "annual_return") or 0.0
    delay = wisdom.purchase_delay_days(balance, saving, rank.target, amount, annual_return)
    name = f"Rank {rank.rank} ({rank.name})"
    if delay is None:
        return (
            f"Saving Rs {saving:,} a month, you won't reach {name} at all, "
            f"so Rs {amount:,} just moves you further from it."
        )

    before = wisdom.months_to_target(balance, saving, rank.target, annual_return)
    after = wisdom.months_to_target(balance - amount, saving, rank.target, annual_return)
    return "\n".join(
        [
            f"Spending Rs {amount:,} delays {name} by about {delay} day{'s' * (delay != 1)}.",
            f"Months to reach it: {before} without it, {after} with it.",
            f"Based on saving Rs {saving:,} a month.",
        ]
    )


def scenarios_report(
    conn: psycopg.Connection,
    scenarios: dict[str, dict],
    today: date,
    months: int = 24,
    target: int | None = None,
    rank_number: int | None = None,
) -> str:
    """Compare what-if scenarios with your current path over `months`.

    The target is `target` if given, else rank `rank_number`, else your next savings rank.
    """
    balance = current_balance(conn, today)
    if balance is None:
        return "No balance yet. Run set-balance first."

    if target is not None:
        goal = f"Rs {target:,}"
    else:
        rank = savings_rank(conn, balance, rank_number)
        if isinstance(rank, str):
            return rank
        target, goal = rank.target, f"Rank {rank.rank} ({rank.name}), Rs {rank.target:,}"

    history = ledger.previous_months(today, 3)
    transactions = db.list_transactions(
        conn, history[0], ledger.first_of_month(today) - timedelta(days=1)
    )
    annual_return = db.get_assumption(conn, "annual_return") or 0.0
    baseline = cicada.baseline_from_history(balance, transactions, history, annual_return)
    if baseline is None:
        return "No transactions in the last 3 full months, so there's no typical month yet."

    rows = cicada.compare_scenarios(baseline, scenarios, target, months)
    spending = sum(baseline.category_expenses.values())
    lines = [
        f"Target: {goal}. Starting from Rs {balance:,}, over {months} months.",
        f"Typical month: income Rs {baseline.monthly_income:,}, spending Rs {spending:,}.",
        "",
    ]
    for row in rows:
        reached = row["months_to_target"]
        if reached is None:
            when = f"not within {months} months"
        elif reached == 0:
            when = "already reached"
        else:
            when = f"reaches it in month {reached}"
        lines.append(f"  {row['name']:<16} Rs {row['final_balance']:>12,}  {when}")
    return "\n".join(lines)


def log_forecast(conn: psycopg.Connection, today: date) -> str:
    """The monthly job: fill in actuals for months that are over, then predict this month.

    Safe to run more than once: a month only ever gets one prediction, and an actual is
    filled in only once.
    """
    lines = []
    entries = db.list_forecasts(conn)
    for month in wisdom.months_needing_actuals(entries, today):
        last = month.replace(day=monthrange(month.year, month.month)[1])
        actual = ledger.monthly_summary(db.list_transactions(conn, month, last), month).savings
        db.fill_actual_saving(conn, month, actual)
        predicted = next(e.predicted_saving for e in entries if e.for_month == month)
        lines.append(f"Filled in {month:%Y-%m}: predicted Rs {predicted:,}, actual Rs {actual:,}.")

    this_month = ledger.first_of_month(today)
    if any(e.for_month == this_month for e in entries):
        lines.append(f"Already have a prediction for {this_month:%Y-%m}.")
        return "\n".join(lines)

    predicted = monthly_saving_estimate(conn, today)
    if predicted is None:
        lines.append("No savings history or budget yet, so no prediction. Run set-budget first.")
        return "\n".join(lines)
    db.insert_forecast(conn, ForecastEntry(today, this_month, predicted))
    lines.append(f"Saved prediction for {this_month:%Y-%m}: Rs {predicted:,}.")
    return "\n".join(lines)


def forecasts_report(conn: psycopg.Connection) -> str:
    """Show each month's predicted and actual saving, and how far off the predictions were."""
    entries = db.list_forecasts(conn)
    if not entries:
        return "No predictions yet. Run log-forecast."

    lines = ["Month     Predicted        Actual           Difference"]
    for e in entries:
        if e.actual_saving is None:
            lines.append(f"{e.for_month:%Y-%m}   Rs {e.predicted_saving:>10,}  pending")
        else:
            diff = e.actual_saving - e.predicted_saving
            lines.append(
                f"{e.for_month:%Y-%m}   Rs {e.predicted_saving:>10,}  "
                f"Rs {e.actual_saving:>10,}  {diff:+,}"
            )
    miss = wisdom.average_miss(entries)
    if miss is not None:
        lines += ["", f"On average the prediction was off by Rs {miss:,}."]
    return "\n".join(lines)
