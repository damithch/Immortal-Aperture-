"""Text shared by the CLI and the MCP server, so both always give the same answer."""

from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date, timedelta

import psycopg

from aperture import cicada, db, ledger, primeval, wallets, wisdom
from aperture.models import (
    BalanceSnapshot,
    ForecastEntry,
    Rank,
    Transaction,
    Transfer,
    Wallet,
)

STATUS_TEXT = {"ahead": "ahead", "on_track": "on track", "behind": "behind"}
KIND_TEXT = {
    "net_worth": "net worth",
    "fund": "fund",
    "recurring_revenue": "side income, last 30 days",
    "salary": "salary, last 30 days",
}


SOURCE_TEXT = {
    "salary": "salary",
    "side": "side income",
    "ownership": "ownership",
    "parents": "from parents",
    "other": "other",
}


def format_transaction(transaction: Transaction) -> str:
    """Return one transaction as a line of text, with its wallet, parents and project tags."""
    line = (
        f"#{transaction.id}  {transaction.date}  {transaction.type:<7}  "
        f"Rs {transaction.amount:>10,}  {transaction.category}"
    )
    tags = []
    if transaction.wallet:
        tags.append(transaction.wallet)
    if transaction.from_parents:
        tags.append("from parents" if transaction.type == "income" else "paid by parents")
    if transaction.project:
        tags.append(f"project: {transaction.project}")
    if tags:
        line += "  [" + ", ".join(tags) + "]"
    return f"{line}  ({transaction.note})" if transaction.note else line


def prepare_transaction(conn: psycopg.Connection, transaction: Transaction) -> Transaction:
    """Check the wallet and parents tags, and fill in the default wallet if none was named.

    - An expense your parents paid directly has no wallet: the money never reached you.
    - Anything else goes to the wallet named, or the default wallet if you have wallets.
    Raises ValueError with a short message when something doesn't fit.
    """
    if transaction.from_parents and transaction.engine is not None:
        raise ValueError("Money from parents has no engine; engine is for your own income.")
    if not transaction.moves_my_money:
        if transaction.wallet is not None:
            raise ValueError("An expense your parents paid directly has no wallet.")
        return transaction
    if transaction.wallet is not None:
        wallet = db.get_wallet(conn, transaction.wallet)
        if wallet is None:
            raise ValueError(f"No wallet called '{transaction.wallet}'. Add it with add-wallet.")
        return replace(transaction, wallet=wallet.name)
    default = db.default_wallet(conn)
    return transaction if default is None else replace(transaction, wallet=default.name)


def save_transaction(conn: psycopg.Connection, transaction: Transaction) -> Transaction:
    """Check a transaction with prepare_transaction, then save it."""
    return db.insert_transaction(conn, prepare_transaction(conn, transaction))


def wallet_balances_before(conn: psycopg.Connection, day: date) -> dict[str, int] | None:
    """Each wallet's balance before `day`'s transactions, or None if you have no wallets."""
    all_wallets = db.list_wallets(conn)
    if not all_wallets:
        return None
    start = min(w.opened_on for w in all_wallets)
    end = day - timedelta(days=1)
    return wallets.wallet_balances(
        all_wallets,
        db.list_transactions(conn, start, end),
        db.list_transfers(conn, start, end),
        day,
    )


@dataclass(frozen=True)
class TodayNumbers:
    """The daily budget numbers, before they're turned into text or JSON."""

    safe_to_spend: int  # the limit for the whole day, not reduced by today's spending
    spent: int
    runway: int | None  # None when there's no spending yet
    balance: int  # this morning, before today's spending
    wallet_count: int | None  # None when you track the balance with set-balance instead
    next_income_date: date


def today_numbers(conn: psycopg.Connection, today: date) -> TodayNumbers | str:
    """Load the numbers and run the daily budget calculations.

    Returns a short message instead when something needed is missing.
    """
    balances = wallet_balances_before(conn, today)
    snapshot = db.latest_balance(conn, today)
    settings = db.get_budget_settings(conn)
    if balances is None and snapshot is None:
        return "No balance yet. Run set-balance or add-wallet first."
    if settings is None:
        return "No budget yet. Run set-budget first."
    if settings.next_income_date <= today:
        return (
            f"Your next income date ({settings.next_income_date}) isn't in the future. "
            "Run set-budget with the new date."
        )

    window_start = today - timedelta(days=primeval.SPEND_WINDOW_DAYS - 1)
    if balances is not None:  # wallets replace set-balance once you have them
        transactions = db.list_transactions(conn, window_start, today)
        balance = wallets.total_balance(balances)
    else:
        transactions = db.list_transactions(conn, min(snapshot.date, window_start), today)
        balance = primeval.balance_at_start_of(today, snapshot.amount, snapshot.date, transactions)
    bills = primeval.bills_due_between(db.list_active_bills(conn), today, settings.next_income_date)
    safe = primeval.safe_to_spend_today(
        balance, bills, settings.savings_target, (settings.next_income_date - today).days
    )
    average = primeval.average_daily_spend(transactions, db.first_transaction_date(conn), today)
    return TodayNumbers(
        safe_to_spend=safe,
        spent=primeval.spent_today(transactions, today),
        runway=primeval.runway_days(balance, average),
        balance=balance,
        wallet_count=None if balances is None else len(balances),
        next_income_date=settings.next_income_date,
    )


def today_report(conn: psycopg.Connection, today: date) -> str:
    """Run the daily budget calculations and return the result as text."""
    numbers = today_numbers(conn, today)
    if isinstance(numbers, str):
        return numbers
    runway = numbers.runway
    lines = [
        f"Safe to spend today:  Rs {numbers.safe_to_spend:,}",
        f"Spent today:          Rs {numbers.spent:,}",
        f"Runway:               {'no spending yet' if runway is None else f'{runway} days'}",
    ]
    if numbers.wallet_count is not None:
        lines.append(
            f"Balance this morning: Rs {numbers.balance:,} across {numbers.wallet_count} wallet(s)"
        )
    return "\n".join(lines)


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

    sources = ledger.income_by_source(transactions, first)
    if len(sources) > 1:  # one source is already the Income line
        lines += ["", "Income by source:"]
        lines += [f"  {SOURCE_TEXT[name]:<14} Rs {amount:>10,}" for name, amount in sources.items()]

    given, paid = ledger.family_totals(transactions, first)
    if paid:
        lines += ["", "Paid by your parents (not in Expenses above):"]
        lines += [
            f"  {category:<14} Rs {amount:>10,}"
            for category, amount in ledger.parents_paid_by_category(transactions, first).items()
        ]
        lines.append(f"Full cost of living (you + parents): Rs {summary.expenses + paid:,}")
    if given or paid:
        lines.append(f"Parents' support this month: Rs {given + paid:,}")

    projects = ledger.income_by_project([t for t in transactions if ledger.in_month(t, first)])
    if projects:
        lines += ["", "Income by project:"]
        lines += [f"  {name:<14} Rs {amount:>10,}" for name, amount in projects.items()]
    return "\n".join(lines)


def current_balance(conn: psycopg.Connection, today: date) -> int | None:
    """Balance at the end of `today`.

    With wallets, it's the total of all wallets. Without, the newest snapshot plus
    everything logged since.
    """
    balances = wallet_balances_before(conn, today + timedelta(days=1))
    if balances is not None:
        return wallets.total_balance(balances)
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


def wallets_start(all_wallets: list[Wallet]) -> BalanceSnapshot | None:
    """Your starting point with wallets: all opening balances, on the first opening day."""
    if not all_wallets:
        return None
    return BalanceSnapshot(
        date=min(w.opened_on for w in all_wallets),
        amount=sum(w.opening_balance for w in all_wallets),
    )


def rank_values(
    conn: psycopg.Connection, rank: Rank, today: date, balance: int | None
) -> tuple[int, int, date] | None:
    """Return (current value, start value, start date) for a rank, or None without a balance.

    Balance ranks start from your first balance snapshot. Income ranks start from 0 on the
    day you logged your first transaction.
    """
    if rank.kind in wisdom.BALANCE_KINDS:
        first = db.earliest_balance(conn) or wallets_start(db.list_wallets(conn))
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
            blocks.append(f"{head}\n  No balance yet. Run set-balance or add-wallet first.")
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
        return "No balance yet. Run set-balance or add-wallet first."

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
        return "No balance yet. Run set-balance or add-wallet first."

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


def add_wallet(conn: psycopg.Connection, wallet: Wallet) -> str:
    """Save a new wallet and say what was saved. Raises ValueError if the name is taken."""
    if db.get_wallet(conn, wallet.name) is not None:
        raise ValueError(f"You already have a wallet called '{wallet.name.strip().lower()}'.")
    saved = db.insert_wallet(conn, wallet)
    default = " It's your default wallet." if saved.is_default else ""
    return (
        f"Saved wallet {saved.name} ({saved.kind}), Rs {saved.opening_balance:,} "
        f"on {saved.opened_on}.{default}"
    )


def transfer(conn: psycopg.Connection, move: Transfer) -> str:
    """Move money between two wallets and say what happened. Raises ValueError if it can't."""
    names = []
    for name in (move.from_wallet, move.to_wallet):
        wallet = db.get_wallet(conn, name)
        if wallet is None:
            raise ValueError(f"No wallet called '{name}'. Add it with add-wallet.")
        names.append(wallet.name)
    if names[0] == names[1]:
        raise ValueError("Pick two different wallets.")
    db.insert_transfer(conn, replace(move, from_wallet=names[0], to_wallet=names[1]))
    return f"Moved Rs {move.amount:,} from {names[0]} to {names[1]} on {move.date}."


def wallets_report(conn: psycopg.Connection, today: date) -> str:
    """Show each wallet's balance at the end of `today`, and the total."""
    all_wallets = db.list_wallets(conn)
    balances = wallet_balances_before(conn, today + timedelta(days=1))
    if balances is None:
        return "No wallets yet. Add one with add-wallet."
    lines = []
    for w in all_wallets:
        default = "  (default)" if w.is_default else ""
        lines.append(f"  {w.name:<14} {w.kind:<6} Rs {balances[w.name]:>12,}{default}")
    lines.append(f"  {'total':<21} Rs {wallets.total_balance(balances):>12,}")
    return "\n".join([f"Wallets at the end of {today}:", *lines])


def year_report(conn: psycopg.Connection, year: int) -> str:
    """Month by month for one year: your income, parents' support, your spending, savings."""
    transactions = db.list_transactions(conn, date(year, 1, 1), date(year, 12, 31))
    if not transactions:
        return f"No transactions in {year}."
    header = (
        f"{'Month':<8} {'Earned':>11} {'Parents gave':>13} {'You spent':>11} "
        f"{'Parents paid':>13} {'Saved':>11}"
    )
    lines = [f"Year {year}", header]
    totals = [0, 0, 0, 0, 0]
    for month_number in range(1, 13):
        month = date(year, month_number, 1)
        if not any(ledger.in_month(t, month) for t in transactions):
            continue
        summary = ledger.monthly_summary(transactions, month)
        given, paid = ledger.family_totals(transactions, month)
        row = [summary.income - given, given, summary.expenses, paid, summary.savings]
        totals = [a + b for a, b in zip(totals, row, strict=True)]
        lines.append(
            f"{month:%Y-%m}  {row[0]:>11,} {row[1]:>13,} {row[2]:>11,} {row[3]:>13,} {row[4]:>11,}"
        )
    lines.append(
        f"{'Total':<8} {totals[0]:>11,} {totals[1]:>13,} {totals[2]:>11,} "
        f"{totals[3]:>13,} {totals[4]:>11,}"
    )
    lines.append(
        "Amounts are whole rupees. Saved = earned + parents gave - you spent. "
        "Parents paid is what they paid for you directly."
    )
    return "\n".join(lines)


def projects_report(conn: psycopg.Connection, year: int) -> str:
    """Income per client project in one year, biggest first."""
    transactions = db.list_transactions(conn, date(year, 1, 1), date(year, 12, 31))
    projects = ledger.income_by_project(transactions)
    if not projects:
        return f"No project income in {year}. Tag income with a project to see it here."
    lines = [f"Project income in {year}:"]
    lines += [f"  {name:<20} Rs {amount:>12,}" for name, amount in projects.items()]
    lines.append(f"  {'total':<20} Rs {sum(projects.values()):>12,}")
    return "\n".join(lines)
