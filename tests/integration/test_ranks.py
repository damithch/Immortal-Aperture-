"""Integration tests: ranks, the ranks report and cost_to_goal against the database."""

from datetime import date

import psycopg

from aperture import db
from aperture.models import BalanceSnapshot, BudgetSettings, Rank, Transaction
from aperture.reports import cost_to_goal_report, ranks_report

TODAY = date(2001, 6, 15)


def test_save_rank_replaces_the_same_number(conn: psycopg.Connection) -> None:
    db.save_rank(conn, Rank(2, "Steady", 50_000, date(2001, 12, 31), "salary"))
    db.save_rank(conn, Rank(1, "Old name", 1, date(2001, 2, 1), "fund"))
    db.save_rank(conn, Rank(1, "Foundation", 1_000_000, date(2001, 11, 28), "fund"))

    assert db.list_ranks(conn) == [
        Rank(1, "Foundation", 1_000_000, date(2001, 11, 28), "fund"),
        Rank(2, "Steady", 50_000, date(2001, 12, 31), "salary"),
    ]


def test_ranks_report(conn: psycopg.Connection) -> None:
    db.save_rank(conn, Rank(1, "Foundation", 1_000_000, date(2001, 12, 1), "fund"))
    db.save_rank(conn, Rank(2, "Proof", 100_000, date(2001, 12, 31), "recurring_revenue"))
    db.insert_balance(conn, BalanceSnapshot(date(2001, 1, 1), 0))
    db.insert_transaction(conn, Transaction(date(2001, 1, 2), 500_000, "income", "pay"))
    db.insert_transaction(
        conn, Transaction(date(2001, 6, 1), 40_000, "income", "client", engine="side")
    )

    assert ranks_report(conn, TODAY).splitlines() == [
        "Rank 1  Foundation (fund)",
        "  Rs 540,000 of Rs 1,000,000 (54%), on track, due 2001-12-01",
        "  Save Rs 76,667 a month to reach it in time.",
        "",
        "Rank 2  Proof (side income, last 30 days)",
        "  Rs 40,000 of Rs 100,000 (40%), behind, due 2001-12-31",
    ]


def test_ranks_report_without_ranks_or_balance(conn: psycopg.Connection) -> None:
    assert ranks_report(conn, TODAY) == "No ranks yet. Add one with add-rank."
    db.save_rank(conn, Rank(1, "Foundation", 1_000_000, date(2001, 12, 1), "net_worth"))
    assert "No balance yet" in ranks_report(conn, TODAY)


def test_cost_to_goal_uses_recent_savings(conn: psycopg.Connection) -> None:
    db.save_rank(conn, Rank(1, "Foundation", 1_000_000, date(2002, 12, 1), "fund"))
    db.insert_balance(conn, BalanceSnapshot(date(2001, 6, 1), 400_000))
    for month in (3, 4, 5):  # Rs 60,000 saved in each of the last 3 full months
        db.insert_transaction(conn, Transaction(date(2001, month, 1), 100_000, "income", "pay"))
        db.insert_transaction(conn, Transaction(date(2001, month, 9), 40_000, "expense", "food"))

    assert cost_to_goal_report(conn, 30_000, TODAY).splitlines() == [
        "Spending Rs 30,000 delays Rank 1 (Foundation) by about 15 days.",
        "Months to reach it: 10 without it, 11 with it.",
        "Based on saving Rs 60,000 a month.",
    ]


def test_cost_to_goal_falls_back_to_the_savings_target(conn: psycopg.Connection) -> None:
    db.save_rank(conn, Rank(1, "Foundation", 1_000_000, date(2002, 12, 1), "fund"))
    db.save_rank(conn, Rank(2, "Steady", 50_000, date(2002, 12, 1), "salary"))
    db.insert_balance(conn, BalanceSnapshot(date(2001, 6, 1), 0))
    db.save_budget_settings(conn, BudgetSettings(100_000, 0, date(2001, 7, 1)))

    assert "won't reach Rank 1" in cost_to_goal_report(conn, 1_000, TODAY)
    assert "doesn't delay it" in cost_to_goal_report(conn, 1_000, TODAY, rank_number=2)
    assert cost_to_goal_report(conn, 1_000, TODAY, rank_number=9) == "There is no rank 9."
