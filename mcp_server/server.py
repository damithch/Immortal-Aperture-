"""MCP server: lets an AI assistant use Immortal Aperture. Run: python -m mcp_server.server

stdout carries the MCP protocol, so never print here. Log to stderr instead.
"""

import datetime as dt
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal

import psycopg
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import Field

from aperture import cicada, db, reports
from aperture.config import ConfigError
from aperture.models import Transaction, normalize_category

mcp = FastMCP("immortal-aperture")


@contextmanager
def open_connection() -> Iterator[psycopg.Connection]:
    """Connect to DATABASE_URL, turning failures into short errors without connection details."""
    try:
        with db.connect() as conn:
            yield conn
    except ConfigError as error:
        raise ToolError(str(error)) from None
    except psycopg.Error as error:
        print(f"Database error: {type(error).__name__}", file=sys.stderr)
        raise ToolError("The database request failed.") from None


@mcp.tool()
def add_transaction(
    type: Literal["income", "expense"],
    amount: Annotated[int, Field(gt=0)],
    category: str,
    date: dt.date | None = None,
    kind: Literal["fixed", "variable"] | None = None,
    engine: Literal["salary", "side", "ownership"] | None = None,
    note: str | None = None,
) -> str:
    """Save one income or expense, and return what was saved.

    Saved transactions can't be edited or deleted here. If the amount, the date, or whether
    it's income or an expense is unclear, ask the user before calling this. Call it once per
    purchase, and afterwards show the user what was saved.

    Args:
        type: "expense" for money spent, "income" for money received.
        amount: Whole rupees, greater than zero.
        category: One or two words, like food, transport or salary.
        date: YYYY-MM-DD. Leave out for today.
        kind: "fixed" for regular bills like rent, "variable" for everyday spending.
        engine: Income only. "salary" for a job, "side" for clients or products,
            "ownership" for something the user owns.
        note: Optional short description.
    """
    if type == "expense" and engine is not None:
        raise ToolError("engine is only for income.")
    try:
        category = normalize_category(category)
    except ValueError as error:
        raise ToolError(str(error)) from None

    transaction = Transaction(
        date=date or dt.date.today(),
        amount=amount,
        type=type,
        category=category,
        kind=kind,
        engine=engine,
        note=note,
    )
    with open_connection() as conn:
        saved = db.insert_transaction(conn, transaction)
    return f"Saved {reports.format_transaction(saved)}"


@mcp.tool()
def today() -> str:
    """Show how much the user can safely spend today, what they've spent, and their runway.

    Amounts are whole rupees. "Safe to spend" is the limit for the whole day, and is not
    reduced by what was already spent today. Runway is how many days the balance lasts at
    the usual daily spending.
    """
    with open_connection() as conn:
        return reports.today_report(conn, dt.date.today())


@mcp.tool()
def monthly_summary(month: str | None = None) -> str:
    """Show one month's income, spending, savings, savings rate and spending per category.

    Amounts are whole rupees. Savings is income minus spending, and can be negative.
    The savings rate is savings as a share of income (0% when there was no income).

    Args:
        month: YYYY-MM, like 2026-12. Leave out for this month.
    """
    if month is None:
        first = dt.date.today().replace(day=1)
    else:
        try:
            first = dt.datetime.strptime(month, "%Y-%m").date()
        except ValueError:
            raise ToolError("month must look like YYYY-MM, for example 2026-12.") from None
    with open_connection() as conn:
        return reports.month_report(conn, first)


@mcp.tool()
def rank_status() -> str:
    """Show progress on every cultivation rank (the user's money goals).

    For each rank: current value, target, percent done, and status. Status is "ahead",
    "on track" or "behind", compared with steady progress from the start date to the
    deadline. Net worth and fund ranks also show the monthly saving needed to make the
    deadline. Amounts are whole rupees.
    """
    with open_connection() as conn:
        return reports.ranks_report(conn, dt.date.today())


@mcp.tool()
def cost_to_goal(amount: Annotated[int, Field(gt=0)], rank: int | None = None) -> str:
    """Say how many days a purchase would delay reaching a savings rank.

    Use it when the user is thinking about buying something. It's an estimate based on
    their average monthly savings over the last 3 months.

    Args:
        amount: The purchase price, whole rupees, greater than zero.
        rank: The rank number to check. Leave out for the next net worth or fund rank
            not reached yet.
    """
    with open_connection() as conn:
        return reports.cost_to_goal_report(conn, amount, dt.date.today(), rank)


@mcp.tool()
def compare_scenarios(
    scenarios: dict[str, dict[str, int | float | str]],
    months: Annotated[int, Field(ge=1, le=600)] = 24,
    target: Annotated[int, Field(gt=0)] | None = None,
    rank: int | None = None,
) -> str:
    """Compare what-if scenarios with the user's current path (Spring Autumn Cicada).

    The forecast starts from today's balance and a typical month (the average of the last
    3 full months). For each scenario it shows the final balance and the month the target
    is reached. A "baseline" row with no changes is always included, so don't add one.

    Args:
        scenarios: Name -> changes. Each change set can use:
            income_change: whole rupees added to monthly income (negative to remove).
            expense_cut_pct: share of spending cut, from 0 to 1 (0.2 means 20%).
            category: cut only this spending category, like "food" (needs expense_cut_pct).
            from_month: month the changes start, 1 for the first month (default).
            Example: {"raise": {"income_change": 50000, "from_month": 6},
                      "less food": {"expense_cut_pct": 0.2, "category": "food"}}
        months: How many months to forecast, default 24.
        target: Target balance in whole rupees. Leave out to use a rank.
        rank: Rank number to aim for. Leave out both target and rank for the next
            net worth or fund rank not reached yet.
    """
    if not scenarios:
        raise ToolError("Give at least one scenario.")
    try:
        cleaned = {name: cicada.validate_overrides(changes) for name, changes in scenarios.items()}
        if cicada.BASELINE in cleaned:
            raise ValueError("'baseline' is always included; give your scenario another name.")
    except ValueError as error:
        raise ToolError(str(error)) from None
    with open_connection() as conn:
        return reports.scenarios_report(conn, cleaned, dt.date.today(), months, target, rank)


if __name__ == "__main__":
    mcp.run()
